import csv, json, os, re, sys, hashlib, pathlib, subprocess, datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONFIRMED_JSON = ROOT / "docs" / "confirmed_payments.json"
RECON_CSV = ROOT / "data" / "lili_reconciled_payments.csv"
LEDGER_CSV = ROOT / "data" / "verified_revenue_ledger.csv"

# The only product/access link to release. Set via env for safety; default is a placeholder.
DOWNLOAD_URL = os.environ.get("NEXUS_DOWNLOAD_URL", "https://tekronrobotics.com/downloads/tekron-nexus?ref={ref}")

def norm_ref(v):
    return (v or "").strip().upper()

def load_confirmed():
    if CONFIRMED_JSON.exists():
        data = json.loads(CONFIRMED_JSON.read_text(encoding="utf-8-sig"))
    else:
        data = {"_notice": "BANK-CONFIRMED LILI PAYMENTS ONLY.", "confirmed": {}}
    data.setdefault("confirmed", {})
    return data

def save_confirmed(data):
    CONFIRMED_JSON.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

def ensure_csv(path, header):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(",".join(header) + "\n", encoding="utf-8")

def append_ledger(row):
    ensure_csv(LEDGER_CSV, ["timestamp","source","reference_id","product","amount","currency","payer","status"])
    # avoid duplicate ledger rows by reference+status
    existing = LEDGER_CSV.read_text(encoding="utf-8", errors="ignore")
    key = f",{row['reference_id']},"
    if key in existing and ",BANK_CONFIRMED" in existing:
        # still allow if not present as confirmed for same ref
        pass
    line = ",".join([row.get(k,"") for k in ["timestamp","source","reference_id","product","amount","currency","payer","status"]])
    with LEDGER_CSV.open("a", encoding="utf-8", newline="") as f:
        f.write(line + "\n")

def git(*args, check=True):
    r = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if check and r.returncode != 0:
        print(r.stdout)
        print(r.stderr)
        raise SystemExit(r.returncode)
    return r

def main():
    if not RECON_CSV.exists():
        print(f"No reconciliation file found at {RECON_CSV}")
        print("Create it (from bank-confirmed Lili records) with columns: reference_id,amount,currency,payer_email,status,download_url(optional)")
        return 2

    data = load_confirmed()
    confirmed = data["confirmed"]

    # read CSV (ignore blank/comment lines)
    lines = []
    for raw in RECON_CSV.read_text(encoding="utf-8-sig").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        lines.append(raw)
    if not lines:
        print("No reconciliation rows found.")
        return 0
    reader = csv.DictReader(lines)
    rows = list(reader)

    added = []
    skipped = []
    for row in rows:
        ref = norm_ref(row.get("reference_id") or row.get("reference") or row.get("id"))
        status = (row.get("status") or "").strip().upper()
        if not ref:
            continue
        # ONLY bank-confirmed records authorize access
        if status not in ("BANK_CONFIRMED", "CONFIRMED", "CLEARED"):
            skipped.append((ref, status or "(no-status)"))
            continue
        if ref in confirmed:
            skipped.append((ref, "already-confirmed"))
            continue
        download_url = (row.get("download_url") or "").strip() or DOWNLOAD_URL.format(ref=ref)
        confirmed[ref] = {
            "download_url": download_url,
            "confirmed_at": datetime.datetime.utcnow().replace(microsecond=0).isoformat() + "Z",
            "amount": (row.get("amount") or "").strip(),
            "currency": (row.get("currency") or "USD").strip(),
            "payer": (row.get("payer_email") or row.get("payer") or "").strip(),
            "source": "lili_bank_confirmed"
        }
        append_ledger({
            "timestamp": confirmed[ref]["confirmed_at"],
            "source": "Lili-Manual-Bank-Confirmed",
            "reference_id": ref,
            "product": "Tekron Nexus",
            "amount": confirmed[ref]["amount"],
            "currency": confirmed[ref]["currency"],
            "payer": confirmed[ref]["payer"],
            "status": "BANK_CONFIRMED"
        })
        added.append(ref)

    if not added:
        print("No new bank-confirmed references to publish.")
        if skipped:
            print("Skipped:", skipped[:10])
        return 0

    save_confirmed(data)
    print(f"Added {len(added)} bank-confirmed reference(s): {added}")

    # In GitHub Actions the workflow handles commit/push. Locally we commit+push automatically.
    if os.environ.get("GITHUB_ACTIONS"):
        print("Running in GitHub Actions; files updated for workflow commit step.")
        return 0

    git("add", "docs/confirmed_payments.json", "data/verified_revenue_ledger.csv")
    if RECON_CSV.exists():
        git("add", "data/lili_reconciled_payments.csv")

    name = git("config", "user.name", check=False).stdout.strip()
    email = git("config", "user.email", check=False).stdout.strip()
    if not name:
        git("config", "user.name", "Tekron Agent")
    if not email:
        git("config", "user.email", "tekron@tekronrobotics.com")

    msg = f"Confirm Lili payments (bank-reconciled): {', '.join(added[:5])}" + ("..." if len(added) > 5 else "")
    commit = git("commit", "-m", msg, check=False)
    if commit.returncode != 0:
        out = (commit.stdout + commit.stderr)
        if "nothing to commit" in out.lower():
            print("Nothing to commit.")
            return 0
        print(out)
        raise SystemExit(commit.returncode)
    print(commit.stdout.strip())

    # pull --rebase to avoid non-fast-forward issues, then push
    git("pull", "--rebase", "origin", "main", check=False)
    push = git("push", "origin", "HEAD:main", check=False)
    print(push.stdout.strip())
    print(push.stderr.strip())
    if push.returncode != 0:
        raise SystemExit(push.returncode)
    print("Pushed. GitHub Pages will redeploy the live portal automatically.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
