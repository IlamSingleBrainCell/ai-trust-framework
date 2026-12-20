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

    def test_browser(self):
        import shutil
        from playwright.sync_api import sync_playwright
        proc = subprocess.Popen([sys.executable,"-m","aitrust.enterprise","serve"])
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
                page.get_by_label("Workspace ID").fill(self.w)
                page.get_by_label("Access token").fill(self.auth["Authorization"][7:])
                page.get_by_text("Open workspace").click()
                page.get_by_text("Issue key").click()
                page.get_by_text("Rotate",exact=True).wait_for()
                page.get_by_text("Revoke",exact=True).click()
                page.get_by_text("Confirm",exact=True).click()
                page.get_by_text("Revoked",exact=True).wait_for()
                page.set_viewport_size({"width":375,"height":800})
                self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)
