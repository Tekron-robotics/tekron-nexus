import argparse, csv, os, pathlib, subprocess, sys, datetime

ROOT = pathlib.Path(__file__).resolve().parents[1]
RECON_CSV = ROOT / "data" / "lili_reconciled_payments.csv"

def main():
    ap = argparse.ArgumentParser(description="Record a BANK-CONFIRMED Lili payment and auto-publish access.")
    ap.add_argument("reference_id", help="Lili reference/transaction ID (must be bank-confirmed first)")
    ap.add_argument("--amount", default="", help="Amount (optional)")
    ap.add_argument("--currency", default="USD")
    ap.add_argument("--payer", default="", help="Payer email/name (optional)")
    ap.add_argument("--download-url", default=os.environ.get("NEXUS_DOWNLOAD_URL",""), help="Secure download URL (or set NEXUS_DOWNLOAD_URL)")
    ap.add_argument("--no-push", action="store_true", help="Update files but do not commit/push")
    args = ap.parse_args()

    ref = (args.reference_id or "").strip().upper()
    if not ref:
        print("reference_id required", file=sys.stderr)
        return 2

    RECON_CSV.parent.mkdir(parents=True, exist_ok=True)
    if not RECON_CSV.exists():
        RECON_CSV.write_text("reference_id,amount,currency,payer_email,status,download_url\n", encoding="utf-8")

    # append as BANK_CONFIRMED (this script should be run ONLY after manual bank reconciliation)
    row = {
        "reference_id": ref,
        "amount": args.amount,
        "currency": args.currency,
        "payer_email": args.payer,
        "status": "BANK_CONFIRMED",
        "download_url": args.download_url,
    }
    # avoid duplicate row
    existing = RECON_CSV.read_text(encoding="utf-8-sig", errors="ignore")
    if f"\n{ref}," in "\n"+existing or f"\r\n{ref}," in existing:
        print(f"{ref} already present in reconciliation CSV.")
    else:
        with RECON_CSV.open("a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["reference_id","amount","currency","payer_email","status","download_url"])
            # write header if file was empty
            if RECON_CSV.stat().st_size == 0:
                w.writeheader()
            w.writerow(row)
        print(f"Recorded BANK_CONFIRMED reference: {ref}")

    if args.no_push:
        print("--no-push set; not publishing.")
        return 0

    # run publisher (which commits + pushes + triggers Pages deploy)
    cmd = [sys.executable, str(ROOT / "scripts" / "publish_confirmed_payments.py")]
    r = subprocess.run(cmd, cwd=ROOT)
    return r.returncode

if __name__ == "__main__":
    raise SystemExit(main())
