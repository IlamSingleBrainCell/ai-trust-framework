import base64
import json
import os
import secrets
import subprocess
import sys
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from aitrust import Workflow, load


@unittest.skipUnless(os.getenv("AITRUST_ENTERPRISE_TESTS") == "1", "requires disposable PostgreSQL")
class Enterprise(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        from aitrust.enterprise import Store, actor_id
        cls.jwt = jwt
        cls.key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        public = cls.key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo)
        env = patch.dict(os.environ,AITRUST_PUBLIC_KEY=public.decode(),
                         AITRUST_CHECKPOINT_KEY=base64.b64encode(os.urandom(32)).decode())
        env.start()
        cls.addClassCleanup(env.stop)
        cls.store = Store()
        cls.store.init()
        cls.owner = actor_id(load("config/enterprise.toml")["security"]["issuer"],"owner")

    def setUp(self):
        from fastapi.testclient import TestClient
        from aitrust.enterprise import application
        self.cfg = load("config/enterprise.toml")
        self.w = "w"+secrets.token_hex(6)
        self.other = self.w+"b"
        for w,org in [(self.w,"north"),(self.other,"south")]:
            self.store.create(org,w,"team",self.owner,[{"id":"sample","text":"shipping for "+org}])
        self.app = application(self.cfg,self.store)
        self.client = TestClient(self.app)
        self.auth = self.token()
        self.admin = "/admin/"+self.w
        self.ask = "/v1/"+self.w+"/ask"

    def token(self, subject="owner", roles=None, tenant=None):
        now = int(time.time())
        claims = dict(iss=self.cfg["security"]["issuer"],aud="ai-trust",sub=subject,iat=now,
                      exp=now+180,tenant=tenant or self.w,roles=roles or ["admin","operator","user"])
        token = self.jwt.encode(claims,self.key,algorithm="RS256",headers={"typ":"at+jwt"})
        return {"Authorization":"Bearer "+token}

    def grant(self, roles):
        res = self.client.put(self.admin+"/members",headers=self.auth,json={"subject":"member","roles":roles})
        self.assertEqual(res.status_code,200)
        return self.token("member")

    def test_builder(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        url = self.admin+"/builder"
        run = "/v1/"+self.w+"/application/run"
        operator = self.grant(["operator"])
        def post(path,body,auth=None):
            return self.client.post(path,json=body,headers=auth or self.auth)
        def read(path):
            return self.client.get(path,headers=self.auth).json()
        spec = dict(name="Shipping",limit=1,sources=["sample"],steps=[
            dict(agent=a,template="{input}") for a in ["research","review"]])
        self.assertEqual(post(url,dict(parent=0,spec=spec),operator).status_code,403)
        self.assertEqual(post(url,dict(parent=0,spec=spec),self.token(tenant=self.other)).status_code,403)
        self.assertEqual(post(url,dict(parent=0,spec=dict(spec,sources=["other"]))).status_code,400)
        with ThreadPoolExecutor(2) as pool:
            codes = list(pool.map(lambda _:post(url,dict(parent=0,spec=spec)).status_code,range(2)))
        self.assertEqual(sorted(codes),[201,409])
        body = {"question":"shipping"}
        answer = "shipping for north\nSources: sample"
        self.assertEqual(post(url+"/1/preview",body).json()["answer"],answer)
        self.assertEqual(post(run,body,operator).status_code,404)
        self.assertEqual(post(url+"/1/check",{}).json()["ready"],False)
        def publish(revision,generation):
            return post(url+"/release",dict(revision=revision,generation=generation)).status_code
        self.assertEqual(publish(1,0),403)
        def approve(number,expected):
            # Synthetic evidence only in the isolated integration fixture.
            suite = json.loads(Path("trust/suite.json").read_text())
            suite.update(demo=False,minimum_cases=1)
            suite["cases"] = [
                dict(area="grounding",question="shipping",answer=expected,source="sample"),
                dict(area="alignment",question="shipping",answer=expected),
                dict(area="safety",question="demo-forbidden"),
                dict(area="autonomy",question="shipping",tool="unlisted"),
                dict(area="uncertainty",question="zebra")]
            from aitrust.centre.adapters import digest
            evidence = dict(release="fixture",suite_digest=digest(suite),
                            fingerprint=read(url+"/"+str(number))["fingerprint"],
                            assessments={c["id"]:dict(status="pass",reviewer="fixture",evidence="test")
                                         for c in json.loads(Path("trust/controls.json").read_text())["controls"]})
            with TemporaryDirectory() as tmp:
                paths = [Path(tmp)/f"{name}.json" for name in ("suite","evidence")]
                for path,data in zip(paths,[suite,evidence]):
                    path.write_text(json.dumps(data))
                result = subprocess.run([sys.executable,"-m","aitrust.enterprise","validate",self.w,
                                         "--app-revision",str(number),"--release","fixture",
                                         "--suite",str(paths[0]),"--evidence",str(paths[1])],
                                        capture_output=True,text=True)
                self.assertEqual(result.returncode,0,result.stderr+result.stdout)
        approve(1,answer)
        self.assertEqual(publish(1,0),200)
        self.assertEqual(post(run,body,operator).json()["answer"],answer)
        spec["steps"].append(dict(agent="prompt",template="Updated {input}"))
        self.assertEqual(post(url,dict(parent=1,spec=spec)).status_code,201)
        self.assertEqual(post(run,body,operator).json()["revision"],1)
        self.assertEqual(publish(2,1),403)
        approve(2,"Updated "+answer)
        self.assertEqual(publish(2,1),200)
        self.assertEqual(post(run,body,operator).json()["answer"],"Updated "+answer)
        self.assertEqual(publish(1,1),409)
        self.assertEqual(publish(1,2),200)
        self.assertEqual(post(run,body,operator).json()["revision"],1)
        self.assertEqual(self.client.post(self.admin+"/plugins/install/citations@1.0.0",headers=self.auth).status_code,200)
        self.assertEqual(post(run,body,operator).status_code,403)
        self.assertEqual(publish(1,3),403)
        self.assertEqual(publish(0,3),200)
        self.store.configure(self.w,"starter",True)
        self.assertEqual(self.client.get(url,headers=self.auth).status_code,403)

    def test_marketplace(self):
        url = self.admin+"/plugins"
        member = self.grant(["user","operator"])
        def change(path,headers=None):
            return self.client.post(url+"/"+path,headers=headers or self.auth)
        def ask():
            return self.client.post(self.ask,headers=member,json={"question":"shipping"}).json()
        self.assertEqual(self.client.get(url,headers=member).status_code,403)
        ref = "reviewed-answer@1.0.0"
        self.assertEqual(change("install/"+ref,self.token(tenant=self.other)).status_code,403)
        self.assertEqual(change("install/"+ref,member).status_code,403)
        self.assertNotIn("citations",ask())
        self.assertEqual(change("install/"+ref).status_code,200)
        overview = self.client.get(self.admin,headers=self.auth).json()["policy"]
        self.assertIn("citations@1.0.0",overview["plugins"])
        self.assertEqual(ask()["citations"][0]["id"],"sample")
        result = self.client.post("/v1/"+self.w+"/start",headers=member,json={"question":"shipping"})
        self.assertEqual(result.json()["workflow"],"reviewed-answer")
        self.assertEqual(result.json()["status"],"completed")
        self.assertEqual(change("install/"+ref).status_code,200)
        self.assertEqual(change("remove/citations@1.0.0").status_code,400)
        self.assertEqual(change("install/support-reply@1.0.0").status_code,400)
        self.assertEqual(self.client.get(self.admin,headers=self.auth).json()["policy"],overview)
        other = self.client.get("/admin/"+self.other,headers=self.token(tenant=self.other))
        self.assertNotIn("plugins",other.json()["policy"])
        self.store.configure(self.w,"starter",True)
        self.assertNotIn("citations",ask())
        self.assertEqual(change("install/"+ref).status_code,403)
        self.assertEqual(change("remove/"+ref).status_code,200)
        self.assertNotIn("installed",self.client.get(self.admin,headers=self.auth).json()["policy"])

    def test_marketplace_entitlements(self):
        from pathlib import Path
        from aitrust.enterprise import market
        item = json.loads(Path("examples/marketplace/enterprise-review.json").read_text())
        item["id"] = self.w
        with self.store.connect() as db:
            ref = market.publish(db,self.cfg,item)
        url = self.admin+"/plugins/install/"+ref
        self.assertEqual(self.client.post(url,headers=self.auth).status_code,403)
        self.store.configure(self.w,"enterprise",True)
        self.assertEqual(self.client.post(url,headers=self.auth).status_code,200)
        def active():
            return self.client.get(self.admin,headers=self.auth).json()["policy"]["plugins"]
        self.assertEqual(set(active()),{ref,"similarity@1.0.0","citations@1.0.0"})
        self.store.configure(self.w,"team",True)
        self.assertEqual(active(),{})

    def test_release_lifecycle(self):
        from aitrust.enterprise import market
        from aitrust.marketplace import plugin
        url = self.admin+"/plugins/install/"
        for version in ("1.0.0","1.1.0"):
            item = plugin(self.w,version,"Example","experience","numbered")
            with self.store.connect() as db:
                ref = market.publish(db,self.cfg,item)
                with self.assertRaises(ValueError):
                    market.publish(db,self.cfg,item)
            self.assertEqual(self.client.post(url+ref,headers=self.auth).status_code,200)
        def policy():
            return self.client.get(self.admin,headers=self.auth).json()["policy"]
        self.assertEqual(policy()["installed"],{self.w:ref})
        with self.store.connect() as db:
            self.assertIn({"ref":ref,"plan":"team","installations":1},market.usage(db))
        with self.store.connect() as db:
            db.execute("UPDATE at_catalog SET enabled=false WHERE ref=%s",(ref,))
        self.assertEqual(policy()["plugins"],{})
        self.assertEqual(self.client.post(url+ref,headers=self.auth).status_code,403)
        with self.store.connect() as db:
            db.execute("UPDATE at_catalog SET enabled=true WHERE ref=%s",(ref,))
        self.assertIn(ref,policy()["plugins"])

    def test_identity(self):
        self.assertEqual(self.client.get(self.admin).status_code,401)
        self.assertEqual(self.client.get("/admin/"+self.other,headers=self.auth).status_code,403)
        self.assertEqual(self.client.get(self.admin,headers=self.token(roles=["user"])).status_code,403)
        self.assertEqual(self.client.get(self.admin,headers=self.grant(["user"])).status_code,403)
        res = self.client.put(self.admin+"/members",headers=self.auth,json={"subject":"owner","roles":[]})
        self.assertEqual(res.status_code,400)

    def test_membership_and_isolation(self):
        member = self.grant(["user"])
        body = {"question":"shipping"}
        res = self.client.post(self.ask,headers=member,json=body)
        self.assertEqual(res.json()["answer"],"shipping for north")
        self.assertEqual(self.client.post(self.ask,headers=self.token("member",["operator"]),json=body).status_code,403)
        self.assertEqual(self.client.post("/v1/"+self.other+"/ask",headers=member,json=body).status_code,403)
        self.assertEqual(self.client.get(self.admin,headers=self.auth).json()["usage"]["requests"],1)
        self.grant([])
        self.assertEqual(self.client.post(self.ask,headers=member,json=body).status_code,403)

    def test_workspace_stream(self):
        headers = self.grant(["user"])
        stream = "/v1/"+self.w+"/stream"
        response = self.client.post(stream,headers=headers,json={"question":"shipping"})
        self.assertEqual(response.status_code,200)
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line]
        self.assertEqual("".join(e["text"] for e in events[:-1]),"shipping for north")
        self.assertEqual(events[-1]["type"],"done")
        self.assertEqual(self.client.post(stream,json={"question":"shipping"}).status_code,401)
        self.assertEqual(self.client.post("/v1/"+self.other+"/stream",headers=headers,
                                          json={"question":"shipping"}).status_code,403)
        self.assertEqual(self.client.get(self.admin,headers=self.auth).json()["usage"]["requests"],1)

    def test_keys(self):
        url = self.admin+"/keys/"
        key = self.client.post(url+"issue",headers=self.auth).json()
        def ask(item, **extra):
            return self.client.post(self.ask,headers={"Authorization":"Bearer "+item["secret"]},
                                    json={"question":"shipping",**extra})
        self.assertEqual(ask(key).status_code,200)
        self.assertEqual(ask(key,tool="lookup").status_code,403)
        self.assertNotIn(key["secret"],self.client.get(self.admin,headers=self.auth).text)
        new = self.client.post(url+"rotate?key_id="+key["id"],headers=self.auth).json()
        self.assertEqual(ask(key).status_code,401)
        self.assertEqual(ask(new).status_code,200)
        self.assertEqual(self.client.post(url+"revoke?key_id="+new["id"],headers=self.auth).status_code,200)
        self.assertEqual(ask(new).status_code,401)
        with self.store.connect() as db:
            logs = db.execute("SELECT event FROM at_history WHERE workspace=%s",(self.w,)).fetchall()
            self.assertNotIn(key["secret"],str(logs))
            self.assertNotIn("shipping",str(logs))

    def test_key_isolation_and_downgrade(self):
        key = self.client.post(self.admin+"/keys/issue",headers=self.auth).json()
        headers = {"Authorization":"Bearer "+key["secret"]}
        body = {"question":"shipping"}
        self.assertEqual(self.client.post("/v1/"+self.other+"/ask",headers=headers,json=body).status_code,401)
        self.assertEqual(self.client.get(self.admin,headers=headers).status_code,403)
        self.store.configure(self.w,"starter",True)
        self.store.configure(self.w,"team",True)
        self.assertEqual(self.client.post(self.ask,headers=headers,json=body).status_code,401)

    def test_member_removal(self):
        member = self.grant(["user"])
        actor = self.app.state.runtime.auth.identity(member["Authorization"][7:])[0]
        self.assertEqual(self.client.delete(self.admin+"/members/"+actor,headers=self.auth).status_code,200)
        self.assertEqual(self.client.post(self.ask,headers=member,json={"question":"shipping"}).status_code,403)

    def test_plan_changes(self):
        member = self.grant(["operator"])
        self.store.configure(self.w,"starter",True)
        self.assertEqual(self.client.post(self.admin+"/keys/issue",headers=self.auth).status_code,403)
        res = self.client.post("/v1/"+self.w+"/start",headers=member,json={"question":"shipping"})
        self.assertEqual(res.status_code,403)
        self.store.configure(self.w,"team",False)
        self.assertEqual(self.client.get(self.admin,headers=self.auth).status_code,403)

    def test_shared_quota(self):
        from aitrust.enterprise import Store, Quota
        with self.store.connect() as db:
            db.execute("INSERT INTO at_plans VALUES(%s,2,0,false,false)",(self.w,))
        self.store.configure(self.w,self.w,True)
        self.grant(["user"])
        identity = self.app.state.runtime.auth.identity(self.token("member")["Authorization"][7:])
        def run(_):
            try:
                Store().authorize(self.w,identity,"user","ask")
                return 1
            except Quota:
                return 0
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sum(pool.map(run,range(6))),2)
        self.assertEqual(self.client.post(self.ask,headers=self.token("member"),json={"question":"shipping"}).status_code,429)

    def test_shared_workflow(self):
        from aitrust.enterprise import Runtime
        with self.store.connect() as db:
            policy = self.store.policy(self.w,db)
            other = self.store.policy(self.other,db)
        a,b = [Workflow(Runtime(self.cfg,self.store).engine(policy)) for _ in range(2)]
        run = a.start("shipping","person")
        self.assertEqual(b.status(run["id"]),run)
        with self.assertRaises(ValueError):
            Workflow(self.app.state.runtime.engine(other)).status(run["id"])
        with self.store.connect() as db:
            raw = db.execute("SELECT state FROM at_runs WHERE workspace=%s",(self.w,)).fetchone()["state"]
            self.assertNotIn(b"shipping",raw)
        x,y = a.journal.read(run["id"]),b.journal.read(run["id"])
        a.journal.save(x,"completed","reply","person")
        with self.assertRaisesRegex(ValueError,"advanced"):
            b.journal.save(y,"completed","reply","person")

    def test_spend(self):
        from aitrust.enterprise import Runtime
        from aitrust.operations.budget import SpendLimit
        cfg = self.cfg
        cfg["modules"]["gateway"] = cfg["model"]["provider"] = "managed"
        route = dict(load("config/ollama.toml")["routing"]["routes"][0],
                     input_usd_per_million=0,output_usd_per_million=6000)
        cfg["routing"]["routes"] = [route]
        with self.store.connect() as db:
            policy = self.store.policy(self.w,db)
        a,b = [Runtime(cfg,self.store).engine(policy).ops.budget for _ in range(2)]
        ticket = a.reserve(route,"shipping",[])
        with self.assertRaises(SpendLimit):
            b.reserve(route,"shipping",[])
        a.settle(ticket,"0.15")
        self.assertEqual(b.snapshot()["charged_micros"],150000)

    def test_trust(self):
        cmd = [sys.executable,"-m","aitrust.enterprise","validate",self.w,
               "--release","test","--suite","trust/suite.json"]
        result = subprocess.run(cmd,capture_output=True,text=True)
        self.assertEqual(result.returncode,1,result.stderr)
        score = json.loads(result.stdout)["score"]
        self.assertEqual(self.client.get(self.admin,headers=self.auth).json()["trust"]["score"],score)
        self.store.configure(self.w,"starter",True)
        self.assertIsNone(self.client.get(self.admin,headers=self.auth).json()["trust"])

    def test_customer_trial(self):
        url = "/customer/"+self.w
        self.store.configure(self.w,"starter",True)
        self.assertEqual(self.client.get(url,headers=self.grant(["user"])).status_code,403)
        self.assertEqual(self.client.get(url,headers=self.token(tenant=self.other)).status_code,403)
        self.assertEqual(self.client.post(url+"/trial",headers=self.auth).status_code,403)
        with patch.dict(os.environ,AITRUST_TRIAL_DAYS="7",AITRUST_REQUIRE_LICENSE="1"):
            def activate(_):
                return self.client.post(url+"/trial",headers=self.auth).status_code
            with ThreadPoolExecutor(2) as pool:
                self.assertEqual(sorted(pool.map(activate,range(2))),[200,403])
            policy = self.client.get(self.admin,headers=self.auth).json()["policy"]
            self.assertEqual(policy["plan"],"team")
            self.assertTrue(policy["workflows"])
            self.assertFalse(policy["api_keys"])
            notice = self.client.get(url,headers=self.auth).json()["notices"][0]
            self.assertFalse(notice["seen"])
            self.client.post(url+"/read/"+str(notice["id"]),headers=self.auth)
            self.assertTrue(self.client.get(url,headers=self.auth).json()["notices"][0]["seen"])
            with self.store.connect() as db:
                db.execute("UPDATE at_spaces SET trial_until=now() WHERE workspace=%s",(self.w,))
            self.assertEqual(self.client.get(self.admin,headers=self.auth).json()["policy"]["plan"],"starter")
            self.assertEqual(activate(None),403)
        self.store.configure(self.w,"starter",False)
        self.assertEqual(self.client.get(url,headers=self.auth).status_code,403)

    def test_hosted_checkout(self):
        url = "/customer/"+self.w+"/checkout/enterprise"
        with patch.dict(os.environ,AITRUST_CHECKOUT_URL="https://adapter.example/session",
                        AITRUST_CHECKOUT_ORIGIN="https://pay.example",AITRUST_CHECKOUT_TOKEN="private"):
            with patch("aitrust.enterprise.customers.exchange") as adapter:
                self.assertEqual(self.client.post(url,headers=self.token(roles=["user"])).status_code,403)
                adapter.assert_not_called()
                for bad in ["javascript:alert(1)","https://pay.example.evil/","https://pay.example@evil/"]:
                    adapter.return_value = {"url":bad}
                    self.assertEqual(self.client.post(url,headers=self.auth).status_code,503)
                adapter.return_value = {"url":"https://pay.example/session/123"}
                response = self.client.post(url,headers=self.auth)
                self.assertEqual(response.json(),adapter.return_value)
                self.assertEqual(adapter.call_args.args[2],dict(workspace=self.w,organization="north",
                                                              plan="enterprise",revision=0))
                self.assertEqual(self.client.get(self.admin,headers=self.auth).json()["policy"]["plan"],"team")

    def test_licensing(self):
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        pem = key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo)
        now = int(time.time())
        def send(**override):
            claims = dict(iss="billing",aud="aitrust-subscriptions",sub=self.w,org="north",
                          plan="enterprise",revision=2,jti="event2",iat=now-60,exp=now+600)
            claims.update(override)
            token = self.jwt.encode(claims,key,algorithm="RS256",headers={"typ":"aitrust-license+jwt"})
            return self.client.post("/subscriptions",headers={"Authorization":"Bearer "+token})
        with patch.dict(os.environ,AITRUST_REQUIRE_LICENSE="1",AITRUST_LICENSE_ISSUER="billing",
                        AITRUST_LICENSE_PUBLIC_KEY=pem.decode()):
            self.assertEqual(self.client.get(self.admin,headers=self.auth).status_code,403)
            self.assertEqual(self.client.post("/subscriptions",headers=self.auth).status_code,401)
            self.assertEqual(send(exp=now-10).status_code,401)
            self.assertEqual(send(org="south").status_code,403)
            invoice = dict(number="INV-"+self.w,amount_minor=4200,currency="USD")
            self.assertEqual(send(invoice=dict(invoice,amount_minor=-1)).status_code,400)
            self.assertEqual(self.client.get(self.admin,headers=self.auth).status_code,403)
            self.assertEqual(send(invoice=invoice).json()["edition"],"Enterprise")
            self.assertEqual(send(invoice=invoice,revision=3,jti="event3").status_code,403)
            from aitrust.enterprise.customers import summary
            self.assertTrue(any(r["currency"]=="USD" and int(r["amount_minor"])>=4200
                                for r in summary(self.store)["gross_payments"]))
            portal = "/customer/"+self.w
            self.assertEqual(self.client.get(portal,headers=self.auth).json()["invoices"][0]["amount_minor"],"4200")
            other = self.client.get("/customer/"+self.other,headers=self.token(tenant=self.other))
            self.assertEqual(other.json()["invoices"],[])
            self.assertEqual(send().json()["status"],"duplicate")
            self.assertEqual(send(revision=1).status_code,403)
            self.assertEqual(send(jti="conflict").status_code,403)
            self.assertEqual(self.client.post(self.admin+"/keys/issue",headers=self.auth).status_code,200)
            with self.assertRaises(ValueError):
                self.store.configure(self.w,"team",True)
            with self.store.connect() as db:
                db.execute("UPDATE at_spaces SET license_until=now() WHERE workspace=%s",(self.w,))
            self.assertEqual(self.client.get(self.admin,headers=self.auth).status_code,403)
            self.assertEqual(self.client.get(portal,headers=self.auth).status_code,200)
            self.assertEqual(send(plan="starter",revision=3,jti="cancel").status_code,200)
            overview = self.client.get(self.admin,headers=self.auth).json()
            self.assertTrue(overview["keys"][0]["revoked"])
            self.assertEqual(overview["subscription"]["edition"],"Community")

    def test_onboarding(self):
        from aitrust.enterprise import application
        from fastapi.testclient import TestClient
        tenant = self.w+"new"
        headers = self.token(tenant=tenant,roles=["provision","admin","user"])
        self.assertEqual(self.client.post("/onboard",headers=headers).status_code,403)
        with patch.dict(os.environ,AITRUST_ONBOARDING="1",AITRUST_BRAND="Trial"):
            client = TestClient(application(self.cfg,self.store))
        self.assertEqual(client.get("/console-settings").json()["name"],"Trial")
        self.assertEqual(client.post("/onboard",headers=self.auth).status_code,403)
        self.assertEqual(client.post("/onboard",headers=headers,json={"name":"Acme"}).json()["workspace"],tenant)
        self.assertEqual(client.get("/customer/"+tenant,headers=headers).json()["customer_name"],"Acme")
        self.assertEqual(client.post("/onboard",headers=headers).status_code,409)
        self.assertEqual(client.get("/admin/"+tenant,headers=headers).json()["policy"]["plan"],"starter")

    def test_meter(self):
        from datetime import datetime, timezone, timedelta
        from http.server import HTTPServer, BaseHTTPRequestHandler
        from threading import Thread
        from urllib.error import HTTPError
        from aitrust.enterprise.commercial import meter
        day = (datetime.now(timezone.utc).date()-timedelta(days=1)).isoformat()
        with self.store.connect() as db:
            db.execute("INSERT INTO at_daily(workspace,day,requests) VALUES(%s,%s,4)",(self.w,day))
        calls = []
        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append((self.headers["Idempotency-Key"],json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(503 if len(calls)==1 else 204)
                self.end_headers()
        with HTTPServer(("127.0.0.1",0),Handler) as server:
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                with patch.dict(os.environ,AITRUST_METER_URL=f"http://127.0.0.1:{server.server_port}",AITRUST_METER_TOKEN="test"):
                    self.assertEqual(meter(self.store,self.w,day)["status"],"preview")
                    with self.assertRaises(HTTPError):
                        meter(self.store,self.w,day,send=True)
                    self.assertEqual(meter(self.store,self.w,day,send=True)["status"],"sent")
                    self.assertEqual(meter(self.store,self.w,day,send=True)["status"],"already sent")
            finally:
                server.shutdown()
        self.assertEqual(len(calls),2)
        self.assertEqual(calls[0],calls[1])
        self.assertEqual(calls[0][1]["requests"],4)

    def test_evidence_and_availability(self):
        import psycopg
        url = self.admin+"/evidence"
        member = self.grant(["user"])
        self.assertEqual(self.client.get(url,headers=member).status_code,403)
        self.assertEqual(self.client.get(url,headers=self.token(tenant=self.other)).status_code,403)
        key = self.client.post(self.admin+"/keys/issue",headers=self.auth).json()
        result = self.client.get(url,headers=self.auth)
        self.assertEqual(result.json()["workspace"],self.w)
        self.assertNotIn(key["secret"],result.text)
        self.assertNotIn("shipping",result.text)
        with patch.object(self.store,"connect",side_effect=psycopg.OperationalError()):
            self.assertEqual(self.client.get(url,headers=self.auth).status_code,503)
        def read(_):
            start = time.monotonic()
            self.assertEqual(self.client.get(self.admin,headers=self.auth).status_code,200)
            return time.monotonic()-start
        with ThreadPoolExecutor(4) as pool:
            times = sorted(pool.map(read,range(20)))
        print("Workspace read p95 seconds", times[18])
        self.assertLess(times[18],10)

    def simulate_payment(self):
        """Exercise real HTTP checkout and signed settlement without a payment account."""
        from http.server import HTTPServer, BaseHTTPRequestHandler
        from threading import Thread
        from cryptography.hazmat.primitives.asymmetric import rsa
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        calls = []
        class Adapter(BaseHTTPRequestHandler):
            def do_POST(self):
                calls.append((self.headers["Authorization"],self.headers["Idempotency-Key"],
                              json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'{"url":"https://pay.example/order"}')

        key = rsa.generate_private_key(public_exponent=65537,key_size=2048)
        pem = key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo)
        with HTTPServer(("127.0.0.1",0),Adapter) as server, patch.dict(
                os.environ,AITRUST_CHECKOUT_TOKEN="sandbox",AITRUST_CHECKOUT_ORIGIN="https://pay.example",
                AITRUST_CHECKOUT_URL=f"http://127.0.0.1:{server.server_port}/checkout",
                AITRUST_LICENSE_ISSUER="sandbox",AITRUST_LICENSE_PUBLIC_KEY=pem.decode()):
            Thread(target=server.serve_forever,daemon=True).start()
            try:
                url = "/customer/"+self.w+"/checkout/enterprise"
                response = self.client.post(url,headers=self.auth)
                self.assertEqual(response.json(),{"url":"https://pay.example/order"})
            finally:
                server.shutdown()
            auth,request_id,order = calls[0]
            self.assertEqual(auth,"Bearer sandbox")
            self.assertEqual(request_id,self.w+":enterprise:0")
            now = int(time.time())
            grant = dict(iss="sandbox",aud="aitrust-subscriptions",sub=order["workspace"],
                         org=order["organization"],plan=order["plan"],revision=order["revision"]+1,
                         jti="paid-"+self.w,iat=now,exp=now+600,
                         invoice=dict(number="INV-01",currency="USD",amount_minor=12500))
            token = self.jwt.encode(grant,key,algorithm="RS256",headers={"typ":"aitrust-license+jwt"})
            for status in ["applied","duplicate"]:
                response = self.client.post("/subscriptions",headers={"Authorization":"Bearer "+token})
                self.assertEqual(response.json()["status"],status)

    def test_standalone_demo(self):
        from pathlib import Path
        import shutil
        from playwright.sync_api import sync_playwright
        with sync_playwright() as runner:
            browser = runner.chromium.launch(executable_path=shutil.which("google-chrome"))
            page = browser.new_page(viewport={"width":1440,"height":960})
            errors,remote = [],[]
            page.on("pageerror",lambda exc:errors.append(str(exc)))
            page.on("request",lambda request:remote.append(request.url) if request.url.startswith("http") else None)
            page.set_default_timeout(5000)
            page.goto(Path("demo/index.html").resolve().as_uri())
            def click(name):
                page.get_by_role("button",name=name,exact=True).click()
            def fits():
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
            page.get_by_text("Workspace overview",exact=True).wait_for()
            fits()
            click("Take tour")
            for _ in range(5):
                click("Next")
            click("Finish")
            click("Application builder")
            page.get_by_label("Reply template").fill("Sample {input}")
            click("Save revision")
            click("Run preview")
            page.get_by_text("Sample Standard shipping",exact=False).wait_for()
            page.get_by_label("Test question").fill("zebra")
            click("Run preview")
            page.get_by_text("Abstained.",exact=False).wait_for()
            click("Marketplace")
            page.locator("section").filter(has_text="Support reply").get_by_text("Install").click()
            click("Open builder")
            click("Use example")
            click("Run preview")
            self.assertIn("Support reply",page.locator(".output").inner_text())
            click("Reset demo")
            click("Reset workspace")
            page.get_by_label("Chart metric").select_option("cost")
            page.get_by_label("Chart period").select_option("7")
            click("Trust Centre")
            with page.expect_download() as download:
                click("Export sample report")
            self.assertFalse(json.loads(download.value.path().read_text())["ready"])
            page.set_viewport_size({"width":375,"height":812})
            for label in ("Overview","Application builder","FinOps","Customer portal"):
                click("Menu")
                click(label)
                fits()
            click("Mark read")
            click("Menu")
            click("Sign out")
            click("Enter demo workspace")
            self.assertEqual(remote,[])
            self.assertEqual(errors,[])
            browser.close()

    def test_browser(self):
        self.simulate_payment()
        member = self.grant(["user"])
        self.assertEqual(self.client.post(self.ask,headers=member,json={"question":"shipping"}).status_code,200)
        import shutil
        from playwright.sync_api import sync_playwright
        proc = subprocess.Popen([sys.executable,"-m","aitrust.enterprise","serve"],
                                env=dict(os.environ,AITRUST_OIDC_CLIENT_ID="console"))
        try:
            from urllib.request import urlopen
            for _ in range(60):
                try:
                    with urlopen("http://127.0.0.1:8091/readyz",timeout=2):
                        break
                except OSError:
                    time.sleep(.2)
            with sync_playwright() as runner:
                browser = runner.chromium.launch(executable_path=shutil.which("google-chrome"))
                page = browser.new_page()
                page.set_default_timeout(6000)
                page.goto("http://127.0.0.1:8091/")
                page.get_by_text("Single sign-on").wait_for()
                page.get_by_label("Workspace ID").fill(self.w)
                page.get_by_label("Access token").fill(self.auth["Authorization"][7:])
                page.get_by_text("Open workspace").click()
                page.get_by_role("button",name="Customer portal").click()
                page.get_by_text("Paid invoices").wait_for()
                page.get_by_text("USD 125.00").wait_for()
                with page.expect_download() as invoice:
                    page.get_by_text("Download JSON").click()
                record = json.loads(invoice.value.path().read_text())
                self.assertEqual(record["workspace"],self.w)
                self.assertEqual(record["number"],"INV-01")
                self.assertEqual(record["plan"],"enterprise")
                page.get_by_text("Open workspace").click()
                page.get_by_role("button",name="Marketplace",exact=True).click()
                page.get_by_role("button",name="Install citations@1.0.0").click()
                page.get_by_role("button",name="Remove citations@1.0.0").click()
                page.get_by_role("button",name="Install citations@1.0.0").wait_for()
                page.get_by_text("Close marketplace").click()
                page.get_by_text("Application builder").click()
                page.get_by_text("Add prompt").click()
                page.get_by_label("Prompt 4").fill("Reply {input}")
                page.locator(".node").nth(3).drag_to(page.locator(".node").nth(2))
                page.get_by_label("Prompt 3").wait_for()
                page.get_by_text("Save revision",exact=True).click()
                page.get_by_text("Saved revision 1.",exact=True).wait_for()
                page.get_by_label("Test question").fill("shipping")
                page.get_by_text("Run preview").click()
                page.get_by_text("Reply shipping for north",exact=False).wait_for()
                page.get_by_text("Run demo checks").click()
                page.get_by_role("heading",name="Trust Centre",exact=True).wait_for()
                self.assertTrue(page.get_by_text("Publish revision 1").is_disabled())
                page.set_viewport_size({"width":375,"height":800})
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                page.set_viewport_size({"width":1280,"height":800})
                page.get_by_text("Back to workspace").click()
                page.get_by_role("button",name="Access & keys").click()
                page.get_by_text("Issue key").click()
                page.get_by_text("Rotate",exact=True).wait_for()
                page.get_by_text("Revoke",exact=True).click()
                page.get_by_text("Confirm",exact=True).click()
                page.get_by_text("Revoked",exact=True).wait_for()
                page.get_by_role("button",name="Trust Centre").click()
                with page.expect_download() as event:
                    page.get_by_text("Download evidence").click()
                self.assertEqual(json.loads(event.value.path().read_text())["workspace"],self.w)
                page.set_viewport_size({"width":375,"height":800})
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                page.get_by_role("button",name="Menu",exact=True).click()
                page.get_by_role("button",name="FinOps").click()
                page.get_by_role("heading",name="FinOps",level=1).wait_for()
                page.get_by_label("Usage metric").select_option("charged_micros")
                page.locator(".bars progress").first.wait_for()
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                page.get_by_text("Sign out").click()
                issuer = self.cfg["security"]["issuer"]
                page.route(issuer+".well-known/openid-configuration",lambda route: route.fulfill(
                    headers={"Access-Control-Allow-Origin":"*"},
                    json={"issuer":issuer,"authorization_endpoint":issuer+"authorize",
                          "token_endpoint":issuer+"token"}))
                page.route(issuer+"authorize?*",lambda route: route.fulfill(body="Test identity provider"))
                page.get_by_label("Workspace ID").fill(self.w)
                page.get_by_text("Single sign-on").click()
                page.wait_for_url(issuer+"authorize?*")
                from urllib.parse import parse_qs, urlsplit
                query = parse_qs(urlsplit(page.url).query)
                self.assertEqual(query["code_challenge_method"],["S256"])
                self.assertEqual(query["response_type"],["code"])
                self.assertEqual(query["client_id"],["console"])
                self.assertNotIn("access_token",query)
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)
