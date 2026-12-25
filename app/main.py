import os, sqlite3, json, uuid, asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
import hmac
from contextvars import ContextVar
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field
from app.sources import search_ted, search_sam
from app.tenants import (init_tenant_registry, create_tenant, get_tenant_for_token, get_tenant_by_id, list_tenants, revoke_tenant, rotate_tenant_token, tenant_db_path)
from app.billing import BillingNotConfigured, create_checkout_session, create_billing_portal_session, handle_stripe_event
from app.plans import public_plans
from app.task_engine import (init_task_db, create_task, get_task, list_tasks, task_events, cancel_task, approve_task, task_artifacts, pause_task, resume_task, count_tasks_since)

DB_PATH = os.getenv('NEXUS_DB', 'nexus.db')
CURRENT_DB_PATH = ContextVar("nexus_current_db_path", default=None)
app = FastAPI(title='TEKRON NEXUS', version='0.1.0', description='Global deal intelligence and autonomous commerce workspace')


def current_db_path():
    return CURRENT_DB_PATH.get() or DB_PATH


@app.middleware("http")
async def require_private_api_token(request: Request, call_next):
    """Authenticate owner or tenant API keys and bind each request to an isolated workspace."""
    if not request.url.path.startswith("/api/"):
        return await call_next(request)
    expected = os.getenv("NEXUS_API_TOKEN", "")
    if len(expected) < 32:
        return JSONResponse(
            status_code=503,
            content={"detail": "Private API is locked: configure a random NEXUS_API_TOKEN of at least 32 characters."},
        )
    supplied = request.headers.get("authorization", "")
    prefix = "Bearer "
    if not supplied.startswith(prefix):
        return JSONResponse(
            status_code=401,
            content={"detail": "A valid Bearer token is required."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    bearer = supplied[len(prefix):]
    if hmac.compare_digest(bearer, expected):
        db_path = DB_PATH
        request.state.is_owner = True
        request.state.tenant_id = "owner"
    else:
        tenant = get_tenant_for_token(DB_PATH, bearer)
        if not tenant:
            return JSONResponse(
                status_code=401,
                content={"detail": "A valid Bearer token is required."},
                headers={"WWW-Authenticate": "Bearer"},
            )
        db_path = tenant_db_path(DB_PATH, tenant["id"])
        if not Path(db_path).is_file():
            return JSONResponse(
                status_code=503,
                content={"detail": "Customer workspace database is unavailable; contact the owner."},
            )
        request.state.is_owner = False
        request.state.tenant_id = tenant["id"]
        request.state.plan = tenant.get("plan", "pilot")
        request.state.subscription_status = tenant.get("subscription_status", "manual")
        request.state.monthly_task_limit = int(tenant.get("monthly_task_limit") or 25)
    context_token = CURRENT_DB_PATH.set(db_path)
    try:
        return await call_next(request)
    finally:
        CURRENT_DB_PATH.reset(context_token)


def db(db_path=None):
    con = sqlite3.connect(db_path or current_db_path())
    con.row_factory = sqlite3.Row
    return con

def init_db(db_path=None):
    with db(db_path) as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS opportunities(id TEXT PRIMARY KEY,title TEXT NOT NULL,buyer TEXT,source TEXT,source_url TEXT,region TEXT,category TEXT,estimated_value REAL,currency TEXT DEFAULT 'USD',deadline TEXT,description TEXT,status TEXT DEFAULT 'discovered',verification TEXT DEFAULT 'unverified',score INTEGER DEFAULT 0,created_at TEXT NOT NULL,updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS contacts(id TEXT PRIMARY KEY,opportunity_id TEXT,name TEXT,organization TEXT,title TEXT,email TEXT,source_url TEXT,verified INTEGER DEFAULT 0,notes TEXT,created_at TEXT NOT NULL,FOREIGN KEY(opportunity_id) REFERENCES opportunities(id));
        CREATE TABLE IF NOT EXISTS outreach(id TEXT PRIMARY KEY,opportunity_id TEXT,contact_id TEXT,channel TEXT DEFAULT 'email',subject TEXT,body TEXT,status TEXT DEFAULT 'draft',created_at TEXT NOT NULL,FOREIGN KEY(opportunity_id) REFERENCES opportunities(id),FOREIGN KEY(contact_id) REFERENCES contacts(id));
        CREATE UNIQUE INDEX IF NOT EXISTS idx_opp_url ON opportunities(source_url) WHERE source_url IS NOT NULL AND source_url <> '';
        ''')
    init_task_db(db_path or current_db_path())

def seed_opportunity_snapshot(db_path=None):
    """Import the latest committed discovery snapshot into the persistent app database."""
    if os.getenv('NEXUS_IMPORT_SNAPSHOT', '0').lower() not in {'1', 'true', 'yes'}:
        return {'enabled': False, 'imported': 0}
    snapshot = Path(os.getenv('NEXUS_SNAPSHOT', 'data/opportunities.json'))
    if not snapshot.exists():
        return {'enabled': True, 'imported': 0, 'warning': 'snapshot file not found'}
    try:
        payload = json.loads(snapshot.read_text(encoding='utf-8'))
        records = payload.get('opportunities', [])
    except (OSError, json.JSONDecodeError, AttributeError):
        return {'enabled': True, 'imported': 0, 'warning': 'snapshot could not be read'}
    imported = 0
    now = datetime.now(timezone.utc).isoformat()
    with db(db_path) as c:
        for item in records:
            title = str(item.get('title') or '').strip()
            if len(title) < 3:
                continue
            source_url = item.get('source_url')
            try:
                c.execute(
                    'INSERT INTO opportunities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (str(uuid.uuid4()), title[:300], item.get('buyer'), item.get('source'),
                     source_url, item.get('region'), item.get('category'),
                     item.get('estimated_value'), item.get('currency') or 'USD',
                     item.get('deadline'), item.get('description'), 'discovered',
                     'unverified', score_opportunity(item), now, now)
                )
                imported += 1
            except sqlite3.IntegrityError:
                pass
    return {'enabled': True, 'imported': imported, 'snapshot_records': len(records),
            'generated_at': payload.get('generated_at')}


@app.on_event('startup')
def startup():
    init_tenant_registry(DB_PATH)
    init_db(DB_PATH)
    seed_opportunity_snapshot(DB_PATH)

class TenantIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)

class CheckoutIn(BaseModel):
    plan: str = Field(min_length=1, max_length=40)

class OpportunityIn(BaseModel):
    title: str = Field(min_length=3, max_length=300)
    buyer: Optional[str] = None
    source: Optional[str] = None
    source_url: Optional[str] = None
    region: Optional[str] = None
    category: Optional[str] = None
    estimated_value: Optional[float] = Field(default=None, ge=0)
    currency: str = 'USD'
    deadline: Optional[str] = None
    description: Optional[str] = None
    verification: str = 'unverified'

class ContactIn(BaseModel):
    opportunity_id: str
    name: Optional[str] = None
    organization: Optional[str] = None
    title: Optional[str] = None
    email: Optional[str] = None
    source_url: Optional[str] = None
    verified: bool = False
    notes: Optional[str] = None

class OutreachIn(BaseModel):
    opportunity_id: str
    contact_id: Optional[str] = None
    subject: str
    body: str

class StatusIn(BaseModel): status: str

def score_opportunity(o):
    score = 0
    value = o.get('estimated_value')
    if value is not None: score += 25 if value >= 1000000 else 18 if value >= 100000 else 10 if value >= 10000 else 4
    if o.get('deadline'): score += 10
    if o.get('buyer'): score += 10
    if o.get('source_url'): score += 10
    if o.get('description'): score += 10
    if o.get('verification') == 'verified': score += 20
    if o.get('category'): score += 5
    return min(score, 100)

def rowdict(row): return dict(row) if row else None


@app.get('/api/billing/plans')
def billing_plans():
    return public_plans()


@app.get('/api/billing/status')
def billing_status(request: Request):
    if getattr(request.state, 'is_owner', False):
        raise HTTPException(403, 'Owner workspace does not use customer subscriptions.')
    tenant = get_tenant_by_id(DB_PATH, request.state.tenant_id)
    if not tenant:
        raise HTTPException(404, 'Customer workspace not found.')
    now = datetime.now(timezone.utc)
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
    used = count_tasks_since(current_db_path(), month_start)
    return {
        'plan': tenant['plan'],
        'subscription_status': tenant['subscription_status'],
        'monthly_task_limit': tenant['monthly_task_limit'],
        'tasks_used_this_month': used,
        'billing_period_end': tenant.get('billing_period_end'),
        'can_manage_billing': bool(tenant.get('stripe_customer_id')),
    }


@app.post('/api/billing/checkout')
def billing_checkout(data: CheckoutIn, request: Request):
    if getattr(request.state, 'is_owner', False):
        raise HTTPException(403, 'Owner workspace does not use customer subscriptions.')
    try:
        url = create_checkout_session(DB_PATH, request.state.tenant_id, data.plan)
        return {'checkout_url': url}
    except BillingNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception:
        raise HTTPException(502, 'Payment provider could not create a checkout session.')


@app.post('/api/billing/portal')
def billing_portal(request: Request):
    if getattr(request.state, 'is_owner', False):
        raise HTTPException(403, 'Owner workspace does not use customer subscriptions.')
    try:
        return {'portal_url': create_billing_portal_session(DB_PATH, request.state.tenant_id)}
    except BillingNotConfigured as exc:
        raise HTTPException(503, str(exc))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception:
        raise HTTPException(502, 'Payment provider could not create a billing portal session.')


@app.post('/webhooks/stripe')
async def stripe_webhook(request: Request):
    webhook_secret = os.getenv('STRIPE_WEBHOOK_SECRET', '').strip()
    if not webhook_secret:
        raise HTTPException(503, 'Stripe webhooks are not configured.')
    payload = await request.body()
    signature = request.headers.get('stripe-signature', '')
    try:
        import stripe
        event = stripe.Webhook.construct_event(payload, signature, webhook_secret)
    except Exception:
        raise HTTPException(400, 'Invalid Stripe webhook signature or payload.')
    try:
        handled = handle_stripe_event(DB_PATH, event)
    except Exception:
        raise HTTPException(500, 'Stripe event could not be applied.')
    return {'received': True, 'handled': handled}


@app.get('/health')
def health(): return {'status':'ok','app':'TEKRON NEXUS','version':'0.1.0'}

@app.post('/api/admin/tenants')
def create_tenant_endpoint(data: TenantIn, request: Request):
    if not getattr(request.state, 'is_owner', False):
        raise HTTPException(403, 'Only the owner can create customer workspaces.')
    try:
        tenant = create_tenant(DB_PATH, data.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    try:
        init_db(tenant_db_path(DB_PATH, tenant['id']))
    except Exception:
        revoke_tenant(DB_PATH, tenant['id'])
        raise HTTPException(500, 'Customer workspace could not be initialized; no active token was issued.')
    return tenant


@app.get('/api/admin/tenants')
def list_tenants_endpoint(request: Request):
    if not getattr(request.state, 'is_owner', False):
        raise HTTPException(403, 'Only the owner can list customer workspaces.')
    return list_tenants(DB_PATH)


@app.post('/api/admin/tenants/{tenant_id}/rotate-token')
def rotate_tenant_token_endpoint(tenant_id: str, request: Request):
    if not getattr(request.state, 'is_owner', False):
        raise HTTPException(403, 'Only the owner can rotate customer tokens.')
    try:
        token = rotate_tenant_token(DB_PATH, tenant_id)
    except ValueError:
        token = None
    if not token:
        raise HTTPException(404, 'Active tenant not found.')
    return {'tenant_id': tenant_id, 'api_token': token}


@app.delete('/api/admin/tenants/{tenant_id}')
def revoke_tenant_endpoint(tenant_id: str, request: Request):
    if not getattr(request.state, 'is_owner', False):
        raise HTTPException(403, 'Only the owner can revoke customer workspaces.')
    try:
        revoked = revoke_tenant(DB_PATH, tenant_id)
    except ValueError:
        revoked = False
    if not revoked:
        raise HTTPException(404, 'Active tenant not found.')
    return {'tenant_id': tenant_id, 'revoked': True}



@app.post('/api/opportunities')
def create_opportunity(data: OpportunityIn):
    now = datetime.now(timezone.utc).isoformat()
    item = data.model_dump()
    item['score'] = score_opportunity(item)
    oid = str(uuid.uuid4())
    try:
        with db() as c:
            c.execute('INSERT INTO opportunities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (oid,item['title'],item['buyer'],item['source'],item['source_url'],item['region'],item['category'],item['estimated_value'],item['currency'],item['deadline'],item['description'],'discovered',item['verification'],item['score'],now,now))
    except sqlite3.IntegrityError:
        raise HTTPException(409, 'An opportunity with this source URL already exists.')
    return {'id':oid, **item, 'status':'discovered','created_at':now}

@app.get('/api/opportunities')
def list_opportunities(q: Optional[str]=None, status: Optional[str]=None, limit: int=100):
    sql = 'SELECT * FROM opportunities WHERE 1=1'; args=[]
    if q: sql += ' AND (title LIKE ? OR buyer LIKE ? OR description LIKE ?)'; args += [f'%{q}%']*3
    if status: sql += ' AND status=?'; args.append(status)
    sql += ' ORDER BY score DESC, created_at DESC LIMIT ?'; args.append(min(max(limit,1),500))
    with db() as c: return [rowdict(r) for r in c.execute(sql,args).fetchall()]

@app.get('/api/opportunities/{oid}')
def get_opportunity(oid: str):
    with db() as c: r=c.execute('SELECT * FROM opportunities WHERE id=?',(oid,)).fetchone()
    if not r: raise HTTPException(404,'Opportunity not found')
    return rowdict(r)

@app.patch('/api/opportunities/{oid}/status')
def update_opportunity_status(oid: str, data: StatusIn):
    allowed={'discovered','researching','qualified','outreach_ready','in_discussion','proposal_sent','won','lost','on_hold'}
    if data.status not in allowed: raise HTTPException(400,'Invalid status')
    with db() as c:
        cur=c.execute('UPDATE opportunities SET status=?,updated_at=? WHERE id=?',(data.status,datetime.now(timezone.utc).isoformat(),oid))
        if not cur.rowcount: raise HTTPException(404,'Opportunity not found')
    return {'id':oid,'status':data.status}

@app.post('/api/contacts')
def create_contact(data: ContactIn):
    cid=str(uuid.uuid4()); now=datetime.now(timezone.utc).isoformat()
    with db() as c:
        if not c.execute('SELECT 1 FROM opportunities WHERE id=?',(data.opportunity_id,)).fetchone(): raise HTTPException(404,'Opportunity not found')
        c.execute('INSERT INTO contacts VALUES (?,?,?,?,?,?,?,?,?,?)',(cid,data.opportunity_id,data.name,data.organization,data.title,data.email,data.source_url,int(data.verified),data.notes,now))
    return {'id':cid,**data.model_dump(),'created_at':now}

@app.get('/api/contacts')
def list_contacts(opportunity_id: Optional[str]=None):
    with db() as c:
        if opportunity_id: rows=c.execute('SELECT * FROM contacts WHERE opportunity_id=? ORDER BY created_at DESC',(opportunity_id,)).fetchall()
        else: rows=c.execute('SELECT * FROM contacts ORDER BY created_at DESC').fetchall()
    return [rowdict(r) for r in rows]

@app.post('/api/outreach')
def create_outreach(data: OutreachIn):
    rid=str(uuid.uuid4()); now=datetime.now(timezone.utc).isoformat()
    with db() as c:
        if not c.execute('SELECT 1 FROM opportunities WHERE id=?',(data.opportunity_id,)).fetchone(): raise HTTPException(404,'Opportunity not found')
        if data.contact_id and not c.execute('SELECT 1 FROM contacts WHERE id=? AND opportunity_id=?',(data.contact_id,data.opportunity_id)).fetchone(): raise HTTPException(400,'Contact does not belong to this opportunity')
        c.execute('INSERT INTO outreach VALUES (?,?,?,?,?,?,?,?)',(rid,data.opportunity_id,data.contact_id,'email',data.subject,data.body,'draft',now))
    return {'id':rid,'status':'draft','subject':data.subject,'body':data.body,'created_at':now}

@app.post('/api/outreach/{rid}/gmail-draft')
async def create_gmail_draft(rid: str):
    """Create a Gmail draft only; this endpoint never sends an email."""
    endpoint = os.getenv('NEXUS_GMAIL_WEBAPP_URL')
    token = os.getenv('NEXUS_GMAIL_WEBHOOK_TOKEN')
    if not endpoint or not token:
        raise HTTPException(503, 'Gmail draft bridge is not configured.')
    with db() as c:
        row = c.execute(
            '''SELECT o.id, o.subject, o.body, o.contact_id, ct.email
               FROM outreach o LEFT JOIN contacts ct ON ct.id=o.contact_id
               WHERE o.id=?''', (rid,)
        ).fetchone()
    if not row:
        raise HTTPException(404, 'Outreach draft not found.')
    draft = dict(row)
    if not draft.get('email'):
        raise HTTPException(422, 'Add a verified recipient email to the linked contact first.')
    if not draft.get('subject') or not draft.get('body'):
        raise HTTPException(422, 'The outreach draft needs a subject and body.')
    import httpx
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(endpoint, json={
                'token': token, 'action': 'create_draft',
                'to': draft['email'], 'subject': draft['subject'], 'body': draft['body']
            })
            response.raise_for_status()
            result = response.json()
    except Exception as exc:
        raise HTTPException(502, f'Gmail draft bridge failed: {type(exc).__name__}')
    if not result.get('ok'):
        raise HTTPException(502, result.get('error', 'Gmail did not confirm draft creation.'))
    with db() as c:
        c.execute("UPDATE outreach SET status='gmail_draft_created' WHERE id=?", (rid,))
    return {'id': rid, 'status': 'gmail_draft_created',
            'gmail_draft_id': result.get('draftId'), 'sent': False}


@app.get('/api/outreach')
def list_outreach(status: Optional[str]='draft'):
    with db() as c:
        rows=c.execute('SELECT * FROM outreach WHERE status=? ORDER BY created_at DESC',(status,)).fetchall() if status else c.execute('SELECT * FROM outreach ORDER BY created_at DESC').fetchall()
    return [rowdict(r) for r in rows]

@app.get('/api/summary')
def summary():
    with db() as c:
        total=c.execute('SELECT COUNT(*) FROM opportunities').fetchone()[0]
        verified=c.execute("SELECT COUNT(*) FROM opportunities WHERE verification='verified'").fetchone()[0]
        qualified=c.execute("SELECT COUNT(*) FROM opportunities WHERE status IN ('qualified','outreach_ready','in_discussion','proposal_sent')").fetchone()[0]
        drafts=c.execute("SELECT COUNT(*) FROM outreach WHERE status='draft'").fetchone()[0]
        value=c.execute("SELECT COALESCE(SUM(estimated_value),0) FROM opportunities WHERE status NOT IN ('lost')").fetchone()[0]
    return {'opportunities':total,'verified_opportunities':verified,'qualified_pipeline':qualified,'outreach_drafts':drafts,'tracked_estimated_value':value,'currency_note':'Values may use mixed currencies; normalize before aggregating.'}

@app.get('/', response_class=HTMLResponse)
def dashboard():
    return '''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TEKRON NEXUS</title><style>body{margin:0;background:#101216;color:#f4f4f4;font:15px Arial}header{padding:26px 5%;background:#191d23;border-bottom:3px solid #f36b21}h1{margin:0;color:#ff792e;letter-spacing:2px}main{padding:25px 5%;max-width:1200px;margin:auto}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:14px}.card{background:#1b2028;padding:18px;border:1px solid #343b45;border-radius:10px}.num{font-size:28px;color:#ff792e;font-weight:bold}table{width:100%;border-collapse:collapse;margin-top:18px}td,th{text-align:left;padding:12px;border-bottom:1px solid #343b45}button{background:#f36b21;color:#111;border:0;padding:10px 14px;border-radius:6px;font-weight:bold;cursor:pointer}input,textarea{background:#11151a;color:#fff;border:1px solid #48515d;padding:10px;border-radius:6px;width:100%;box-sizing:border-box;margin:5px 0 12px}.muted{color:#aab2bd}.pill{color:#ff9b62}</style></head><body><header><h1>TEKRON NEXUS</h1><div class="muted">Find the Opportunity. Make the Connection. Close the Deal.</div></header><main><section class="card" style="margin-bottom:18px"><strong>Private API access</strong><p class="muted">Paste the owner API token configured by the operator. It stays in this browser tab only.</p><input id="api-token" type="password" autocomplete="off" placeholder="NEXUS_API_TOKEN"><button type="button" onclick="saveToken()">Unlock workspace</button><span id="auth-msg" class="muted"></span></section><div class="cards" id="stats"></div><h2>Discover opportunities</h2><div style="display:flex;gap:10px;align-items:center;max-width:760px"><input id="discovery-query" placeholder="Search robotics, infrastructure, logistics, energy..." style="margin:5px 0"><button type="button" onclick="discover()">Search TED + SAM.gov</button></div><p id="discovery-msg" class="muted">Search both public procurement sources at once. SAM.gov requires its API key; TED can run without one.</p><h2>Opportunity pipeline</h2><p class="muted">Only verified source records are labelled verified. Draft outreach is not sent automatically.</p><table><thead><tr><th>Opportunity</th><th>Buyer</th><th>Value</th><th>Score</th><th>Status</th><th>Evidence</th></tr></thead><tbody id="rows"></tbody></table><section id="billing-panel" class="card" style="display:none"><h2>Plan and billing</h2><p id="billing-status" class="muted"></p><label>Choose a monthly plan</label><select id="billing-plan"><option value="starter">Starter — $29/month — 100 tasks</option><option value="pro">Pro — $99/month — 500 tasks</option><option value="business">Business — $299/month — 2,000 tasks</option></select><button id="checkout-button" type="button">Subscribe / upgrade</button><button id="billing-portal-button" type="button" style="display:none">Manage billing</button><p id="billing-msg" class="muted">Payments are unavailable until Tekron configures Stripe.</p></section><section id="tenant-admin" class="card" style="display:none"><h2>Customer workspaces</h2><p class="muted">Owner-only workspace management. New customer API tokens are displayed once; deliver them securely and do not share them publicly.</p><form id="tenant-form"><label>Customer / workspace name</label><input id="tenant-name" required minlength="2" maxlength="120" placeholder="Customer company name"><button type="submit">Create customer workspace</button></form><p id="tenant-msg" class="muted"></p><label>New customer API token (shown once)</label><textarea id="tenant-token" rows="2" readonly placeholder="A new token will appear here after workspace creation."></textarea><button id="copy-tenant-token" type="button">Copy token</button><table><thead><tr><th>Workspace</th><th>Created</th><th>Status</th><th>Action</th></tr></thead><tbody id="tenant-rows"></tbody></table></section><h2>Autonomous task console</h2><button type="button" onclick="loadTasks().catch(e=>document.getElementById('task-msg').textContent=e.message)">Refresh tasks</button><p class="muted">Submit text tasks, official TED/SAM.gov procurement research, or read-only public-web research. NEXUS creates Markdown deliverables; it does not log in, submit forms, send messages, make purchases, or change accounts.</p><form id="task-form"><label>Task title</label><input id="task-title" required minlength="1" maxlength="200" placeholder="Prepare a buyer research brief"><label>Objective</label><textarea id="task-objective" required rows="3" placeholder="Describe the finished result you want."></textarea><label>Agent mode</label><select id="task-agent"><option value="text">Text assistant (model provider key required)</option><option value="procurement_research">Live procurement research (TED + SAM.gov)</option><option value="web_research">Read-only public-web research (no model key needed)</option><option value="deep_research">Deep research: browser researcher + AI analyst (model key required)</option></select><label>Background / context</label><textarea id="task-context" rows="3" placeholder="Paste notes, links, requirements, or source material."></textarea><label><input id="task-approval" type="checkbox"> Hold for owner approval before execution</label><button type="submit">Queue task</button></form><p id="task-msg" class="muted"></p><table><thead><tr><th>Task</th><th>Status</th><th>Attempts</th><th>Updated</th><th>Actions</th></tr></thead><tbody id="task-rows"></tbody></table><h2>Add opportunity</h2><form id="form"><label>Title</label><input name="title" required minlength="3"><label>Buyer / organization</label><input name="buyer"><label>Source URL</label><input name="source_url" type="url"><label>Estimated value (numeric)</label><input name="estimated_value" type="number" min="0" step="0.01"><label>Currency</label><input name="currency" value="USD"><label>Region</label><input name="region"><label>Category</label><input name="category"><label>Deadline</label><input name="deadline" placeholder="YYYY-MM-DD"><label>Description</label><textarea name="description" rows="3"></textarea><button>Add to pipeline</button></form><p id="msg" class="muted"></p></main><script>function apiFetch(url,options={}){let token=sessionStorage.getItem('nexus_api_token')||'';let headers=new Headers(options.headers||{});if(token)headers.set('Authorization','Bearer '+token);return fetch(url,{...options,headers})}function saveToken(){let value=document.getElementById('api-token').value.trim();sessionStorage.setItem('nexus_api_token',value);document.getElementById('auth-msg').textContent='Checking token...';load().catch(e=>document.getElementById('auth-msg').textContent='Unlock failed: '+e.message)}async function load(){let sr=await apiFetch('/api/summary');let s=await sr.json();if(!sr.ok)throw new Error(s.detail||'API access denied');document.getElementById('stats').innerHTML=[['Opportunities',s.opportunities],['Verified',s.verified_opportunities],['Qualified',s.qualified_pipeline],['Outreach drafts',s.outreach_drafts],['Tracked value',s.tracked_estimated_value.toLocaleString()]].map(x=>`<div class="card"><div class="muted">${x[0]}</div><div class="num">${x[1]}</div></div>`).join('');let ar=await apiFetch('/api/opportunities');let a=await ar.json();if(!ar.ok)throw new Error(a.detail||'Unable to load opportunities');document.getElementById('rows').innerHTML=a.map(o=>`<tr><td>${esc(o.title)}</td><td>${esc(o.buyer||'—')}</td><td>${esc(o.currency)} ${o.estimated_value??'—'}</td><td>${o.score}</td><td>${esc(o.status)}</td><td class="pill">${esc(o.verification)}</td></tr>`).join('')||'<tr><td colspan="6">No opportunities yet. Add one below.</td></tr>';await loadTasks();await loadTenantAdmin();await loadBilling()}async function loadTasks(){let r=await apiFetch('/api/tasks?limit=100');let tasks=await r.json();if(!r.ok)throw new Error(tasks.detail||'Unable to load tasks');document.getElementById('task-rows').innerHTML=tasks.map(t=>{let actions='';let id=esc(t.id);if(t.status==='waiting_for_approval')actions+=`<button type="button" data-action="approve" data-task-id="${id}">Approve</button>`;if(['queued','running','planning','verifying'].includes(t.status))actions+=`<button type="button" data-action="pause" data-task-id="${id}">Pause</button>`;if(t.status==='paused')actions+=`<button type="button" data-action="resume" data-task-id="${id}">Resume</button>`;if(!['completed','failed','cancelled'].includes(t.status))actions+=`<button type="button" data-action="cancel" data-task-id="${id}">Cancel</button>`;if(t.result&&t.result.artifact)actions+=`<button type="button" data-action="download" data-task-id="${id}" data-artifact-id="${esc(t.result.artifact.id)}">Download result</button>`;return `<tr><td>${esc(t.title)}</td><td>${esc(t.status)}</td><td>${t.attempts}/${t.max_attempts}</td><td>${esc(t.updated_at)}</td><td>${actions||'—'}</td></tr>`}).join('')||'<tr><td colspan="5">No tasks queued yet.</td></tr>'}async function loadTenantAdmin(){let panel=document.getElementById('tenant-admin');let r=await apiFetch('/api/admin/tenants');if(r.status===403){panel.style.display='none';return}let tenants=await r.json();if(!r.ok)throw new Error(tenants.detail||'Unable to load customer workspaces');panel.style.display='block';document.getElementById('tenant-rows').innerHTML=tenants.map(t=>`<tr><td>${esc(t.name)}</td><td>${esc(t.created_at)}</td><td>${t.active?'Active':'Revoked'}</td><td>${t.active?`<button type="button" data-tenant-action="rotate" data-tenant-id="${esc(t.id)}">Rotate token</button><button type="button" data-tenant-action="revoke" data-tenant-id="${esc(t.id)}">Revoke</button>`:'—'}</td></tr>`).join('')||'<tr><td colspan="4">No customer workspaces yet.</td></tr>'}async function loadBilling(){let panel=document.getElementById('billing-panel');let r=await apiFetch('/api/billing/status');if(r.status===403){panel.style.display='none';return}let data=await r.json();if(!r.ok)throw new Error(data.detail||'Unable to load billing status');panel.style.display='block';document.getElementById('billing-status').textContent='Plan: '+data.plan+' | Status: '+data.subscription_status+' | Tasks this month: '+data.tasks_used_this_month+'/'+data.monthly_task_limit;document.getElementById('billing-portal-button').style.display=data.can_manage_billing?'inline-block':'none';if(['starter','pro','business'].includes(data.plan))document.getElementById('billing-plan').value=data.plan}async function discover(){let q=document.getElementById('discovery-query').value.trim();let out=document.getElementById('discovery-msg');if(q.length<2){out.textContent='Enter at least 2 characters.';return}out.textContent='Searching TED and SAM.gov...';try{let r=await apiFetch('/api/discovery/search?'+new URLSearchParams({query:q}),{method:'POST'});let j=await r.json();if(!r.ok)throw new Error(j.detail||'Search failed');let parts=Object.entries(j.sources).map(([n,s])=>n+': '+s.status+(s.imported!==undefined?' — '+s.imported+' new, '+s.duplicates_skipped+' duplicates':' — '+(s.error||'')));out.textContent='Discovery complete. '+j.totals.imported+' new opportunities imported. '+parts.join(' | ');load()}catch(e){out.textContent='Discovery error: '+e.message}}function esc(v){return String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}document.getElementById('form').addEventListener('submit',async e=>{e.preventDefault();let d=Object.fromEntries(new FormData(e.target));d.estimated_value=d.estimated_value?Number(d.estimated_value):null;let r=await apiFetch('/api/opportunities',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(d)});let j=await r.json();document.getElementById('msg').textContent=r.ok?'Opportunity added. ID: '+j.id:(j.detail||'Unable to save');if(r.ok){e.target.reset();load()}});document.getElementById('task-form').addEventListener('submit',async e=>{e.preventDefault();let payload={title:document.getElementById('task-title').value.trim(),objective:document.getElementById('task-objective').value.trim(),payload:{context:document.getElementById('task-context').value,agent:document.getElementById('task-agent').value},requires_approval:document.getElementById('task-approval').checked};let r=await apiFetch('/api/tasks',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});let j=await r.json();document.getElementById('task-msg').textContent=r.ok?'Task queued: '+j.id:(j.detail||'Unable to queue task');if(r.ok){e.target.reset();await loadTasks()}});document.getElementById('checkout-button').addEventListener('click',async()=>{let msg=document.getElementById('billing-msg');let r=await apiFetch('/api/billing/checkout',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({plan:document.getElementById('billing-plan').value})});let j=await r.json();if(!r.ok){msg.textContent=j.detail||'Checkout is not available.';return}window.location.href=j.checkout_url});document.getElementById('billing-portal-button').addEventListener('click',async()=>{let msg=document.getElementById('billing-msg');let r=await apiFetch('/api/billing/portal',{method:'POST'});let j=await r.json();if(!r.ok){msg.textContent=j.detail||'Billing portal is not available.';return}window.location.href=j.portal_url});document.getElementById('tenant-form').addEventListener('submit',async e=>{e.preventDefault();let r=await apiFetch('/api/admin/tenants',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:document.getElementById('tenant-name').value.trim()})});let j=await r.json();if(!r.ok){document.getElementById('tenant-msg').textContent=j.detail||'Unable to create workspace';return}document.getElementById('tenant-token').value=j.api_token;document.getElementById('tenant-msg').textContent='Workspace created. Copy and securely deliver this token now; it will not be shown again.';e.target.reset();await loadTenantAdmin()});document.getElementById('copy-tenant-token').addEventListener('click',async()=>{let token=document.getElementById('tenant-token').value;if(!token){document.getElementById('tenant-msg').textContent='No new token to copy.';return}try{await navigator.clipboard.writeText(token);document.getElementById('tenant-msg').textContent='Token copied. Store it securely.'}catch(error){document.getElementById('tenant-msg').textContent='Clipboard access was blocked; select and copy the token manually.'}});document.getElementById('tenant-rows').addEventListener('click',async e=>{let button=e.target.closest('button[data-tenant-action]');if(!button)return;let id=encodeURIComponent(button.dataset.tenantId);if(button.dataset.tenantAction==='rotate'){if(!window.confirm('Replace this customer API token? The old token will stop working immediately.'))return;let r=await apiFetch('/api/admin/tenants/'+id+'/rotate-token',{method:'POST'});let j=await r.json();document.getElementById('tenant-msg').textContent=r.ok?'Token rotated. Copy and securely deliver the new token; the old token is invalid.':(j.detail||'Unable to rotate token');if(r.ok)document.getElementById('tenant-token').value=j.api_token;return}if(button.dataset.tenantAction==='revoke'){if(!window.confirm('Revoke this customer API token?'))return;let r=await apiFetch('/api/admin/tenants/'+id,{method:'DELETE'});let j=await r.json();document.getElementById('tenant-msg').textContent=r.ok?'Customer token revoked.':(j.detail||'Unable to revoke token');if(r.ok)await loadTenantAdmin()}});document.getElementById('task-rows').addEventListener('click',async e=>{let button=e.target.closest('button[data-action]');if(!button)return;let id=button.dataset.taskId;let action=button.dataset.action;let msg=document.getElementById('task-msg');try{if(action==='download'){let detail=await apiFetch('/api/tasks/'+encodeURIComponent(id)+'/artifacts/'+encodeURIComponent(button.dataset.artifactId));if(!detail.ok)throw new Error('Artifact download failed');let url=URL.createObjectURL(await detail.blob());let a=document.createElement('a');a.href=url;a.download='nexus-task-'+id+'.md';document.body.appendChild(a);a.click();a.remove();URL.revokeObjectURL(url);msg.textContent='Task deliverable downloaded.';return}let options={method:'POST'};if(action==='approve'){options.headers={'Content-Type':'application/json'};options.body=JSON.stringify({approved_by:'owner token'})}let r=await apiFetch('/api/tasks/'+encodeURIComponent(id)+'/'+action,options);let j=await r.json();if(!r.ok)throw new Error(j.detail||'Task action failed');msg.textContent='Task '+action+' successful.';await loadTasks()}catch(error){msg.textContent=error.message}});if(sessionStorage.getItem('nexus_api_token')){load().catch(e=>document.getElementById('auth-msg').textContent='Unable to load workspace: '+e.message);setInterval(()=>loadTasks().catch(e=>document.getElementById('task-msg').textContent=e.message),10000)}else document.getElementById('auth-msg').textContent='Workspace locked. Enter the owner token.';</script></body></html>'''


@app.get('/api/sources')
def source_status():
    return {
        'sources': [
            {'name': 'TED', 'region': 'European Union', 'authentication': 'Not required for published-notice search', 'status': 'available'},
            {'name': 'SAM.gov', 'region': 'United States federal', 'authentication': 'SAM_API_KEY required', 'status': 'configured' if os.getenv('SAM_API_KEY') else 'awaiting_api_key'}
        ]
    }


async def _import_source_records(records):
    imported = 0
    duplicates = 0
    now = datetime.now(timezone.utc).isoformat()
    with db() as c:
        for item in records:
            item['score'] = score_opportunity(item)
            try:
                c.execute(
                    'INSERT INTO opportunities VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (str(uuid.uuid4()), item['title'], item['buyer'], item['source'], item['source_url'],
                     item['region'], item['category'], item['estimated_value'], item['currency'],
                     item['deadline'], item['description'], 'discovered', 'unverified',
                     item['score'], now, now)
                )
                imported += 1
            except sqlite3.IntegrityError:
                duplicates += 1
    return {'imported': imported, 'duplicates_skipped': duplicates, 'returned_by_source': len(records)}


@app.post('/api/discovery/search')
async def discover_opportunities(query: str, limit: int = 50):
    """Search all configured public procurement sources; partial results are retained."""
    query = query.strip()
    if len(query) < 2:
        raise HTTPException(422, 'Query must contain at least 2 characters.')
    limit = min(max(limit, 1), 100)
    source_calls = {
        'TED': search_ted(query, limit),
        'SAM.gov': search_sam(query, limit),
    }
    names = list(source_calls)
    results = await asyncio.gather(*source_calls.values(), return_exceptions=True)
    summary = {'query': query, 'sources': {}, 'totals': {'imported': 0, 'duplicates_skipped': 0}}
    for name, result in zip(names, results):
        if isinstance(result, Exception):
            summary['sources'][name] = {
                'status': 'unavailable',
                'error': str(result)[:500],
                'imported': 0,
                'duplicates_skipped': 0,
            }
            continue
        imported = await _import_source_records(result)
        summary['sources'][name] = {'status': 'ok', **imported}
        summary['totals']['imported'] += imported['imported']
        summary['totals']['duplicates_skipped'] += imported['duplicates_skipped']
    summary['status'] = 'ok' if any(s['status'] == 'ok' for s in summary['sources'].values()) else 'unavailable'
    return summary




@app.post('/api/sources/ted/search')
async def import_ted(query: str, limit: int = 50):
    try:
        records = await search_ted(query, limit)
        result = await _import_source_records(records)
        return {'source': 'TED', 'query': query, **result}
    except Exception as exc:
        raise HTTPException(502, f'TED source request failed: {type(exc).__name__}: {exc}')


@app.post('/api/sources/sam/search')
async def import_sam(keyword: str = '', limit: int = 50):
    try:
        records = await search_sam(keyword, limit)
        result = await _import_source_records(records)
        return {'source': 'SAM.gov', 'keyword': keyword, **result}
    except RuntimeError as exc:
        raise HTTPException(503, str(exc))
    except Exception as exc:
        raise HTTPException(502, f'SAM.gov source request failed: {type(exc).__name__}: {exc}')


# Durable task API. The service is not production-safe for public exposure until
# authentication/authorization is deployed; see DEPLOYMENT.md.
class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=1, max_length=10000)
    payload: dict = Field(default_factory=dict)
    priority: int = Field(default=50, ge=0, le=100)
    max_attempts: int = Field(default=3, ge=1, le=10)
    requires_approval: bool = False
    idempotency_key: Optional[str] = Field(default=None, max_length=200)


class ApprovalIn(BaseModel):
    approved_by: str = Field(min_length=1, max_length=200)


@app.post('/api/tasks')
def submit_task(data: TaskIn, request: Request):
    if not getattr(request.state, 'is_owner', False):
        status = getattr(request.state, 'subscription_status', 'manual')
        if status not in {'manual', 'active', 'trialing'}:
            raise HTTPException(402, 'An active NEXUS subscription is required to submit tasks.')
        limit = int(getattr(request.state, 'monthly_task_limit', 25))
        now = datetime.now(timezone.utc)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).isoformat()
        used = count_tasks_since(current_db_path(), month_start)
        if used >= limit:
            raise HTTPException(429, f'Monthly task limit reached ({used}/{limit}). Upgrade your plan to continue.')
    try:
        return create_task(
            current_db_path(), title=data.title, objective=data.objective,
            payload=data.payload, priority=data.priority,
            max_attempts=data.max_attempts,
            requires_approval=data.requires_approval,
            idempotency_key=data.idempotency_key,
        )
    except ValueError as exc:
        raise HTTPException(422, str(exc))


@app.get('/api/tasks')
def get_tasks(status: Optional[str] = None, limit: int = 100):
    return list_tasks(current_db_path(), status=status, limit=limit)


@app.get('/api/tasks/{task_id}')
def get_task_detail(task_id: str):
    task = get_task(current_db_path(), task_id)
    if not task:
        raise HTTPException(404, 'Task not found')
    task['events'] = task_events(current_db_path(), task_id)
    task['artifacts'] = task_artifacts(current_db_path(), task_id)
    return task


@app.get('/api/tasks/{task_id}/artifacts/{artifact_id}')
def download_task_artifact(task_id: str, artifact_id: str):
    if not get_task(current_db_path(), task_id):
        raise HTTPException(404, 'Task not found')
    artifact = next(
        (item for item in task_artifacts(current_db_path(), task_id) if item['id'] == artifact_id),
        None,
    )
    if not artifact:
        raise HTTPException(404, 'Artifact not found')
    root = Path(os.getenv('NEXUS_ARTIFACTS_DIR', 'artifacts')).resolve()
    filename = Path(artifact['uri']).name
    if filename != artifact['uri']:
        raise HTTPException(404, 'Artifact not found')
    path = (root / filename).resolve()
    if path.parent != root or not path.is_file():
        raise HTTPException(404, 'Artifact file is unavailable')
    return FileResponse(
        path, media_type=artifact['media_type'] or 'application/octet-stream',
        filename=artifact['name'],
    )


@app.post('/api/tasks/{task_id}/approve')
def approve_task_endpoint(task_id: str, data: ApprovalIn):
    if not approve_task(current_db_path(), task_id, data.approved_by):
        raise HTTPException(409, 'Task is not awaiting approval')
    return get_task(current_db_path(), task_id)


@app.post('/api/tasks/{task_id}/pause')
def pause_task_endpoint(task_id: str):
    if not pause_task(current_db_path(), task_id):
        raise HTTPException(409, 'Task cannot be paused in its current state')
    return get_task(current_db_path(), task_id)


@app.post('/api/tasks/{task_id}/resume')
def resume_task_endpoint(task_id: str):
    if not resume_task(current_db_path(), task_id):
        raise HTTPException(409, 'Task is not paused')
    return get_task(current_db_path(), task_id)


@app.post('/api/tasks/{task_id}/cancel')
def cancel_task_endpoint(task_id: str):
    if not cancel_task(current_db_path(), task_id):
        raise HTTPException(409, 'Task cannot be cancelled')
    return get_task(current_db_path(), task_id)
