from bridge import *
import tempfile,unittest
from unittest.mock import patch
class Test(unittest.TestCase):
 def test_pair(self):
    with tempfile.TemporaryDirectory() as db:
        b=Bridge("test.ts.net:8443",Organizer(Path(db)),storage=db)
        srv=create_server(b,host="127.0.0.1",port=0)
        threading.Thread(target=srv.run,daemon=True).start()
        c=http.client.HTTPConnection("127.0.0.1",srv.effective_port,timeout=4)
        cookie=""
        def post(path,status=200,origin="https://"+b.host,**obj):
            c.request("POST","/"+path,json.dumps(obj),{"Content-Type":"application/json","Origin":origin,"Host":b.host,"Cookie":cookie})
            r=c.getresponse()
            data=json.loads(r.read())
            self.assertEqual(status,r.status)
            return r.getheader("Set-Cookie") if path=="pair" and status==200 else data
        try:
            post("state",403)
            t=b.issue()
            post("pair",403,ticket="bad")
            post("pair",403,ticket=t,origin="https://other.invalid")
            b.until=0
            post("pair",403,ticket=t)
            t=b.issue()
            token=post("pair",ticket=t)
            self.assertIn("HttpOnly",token)
            cookie=token.split(";")[0]
            post("pair",403,ticket=t)
            self.assertIn("Max-Age=15552000",token)
            self.assertNotIn(cookie.split("=")[1],b.file.read_text())
            original=b.expiry
            with patch("bridge.time",wraps=time) as clock:
                clock.time.return_value=original-100
                restored=Bridge(b.host,b.org,storage=db)
                self.assertEqual(restored.session,b.session)
                self.assertIsNone(Bridge("other",b.org,storage=db).session)
                post("state")
                self.assertGreater(b.expiry,original)
            with patch("bridge.time",wraps=time) as clock:
                clock.time.return_value=b.expiry+1
                self.assertIsNone(Bridge(b.host,b.org,storage=db).session)
                post("state",403)
            post("task",text="Sample")
            post("note",text="An idea")
            self.assertEqual(post("state")["tasks"],["Sample"])
            self.assertEqual(post("state")["notes"],["An idea"])
            post("task",403,origin="https://other.invalid",text="bad")
            post("execute",400)
            post("ask",400,model="other",text="hello")
            with patch("bridge.ollama",return_value={"message":{"content":"Hello"}}):
                self.assertEqual(post("ask",text="hello",model="Gemma")["answer"],"Hello")
            with patch("bridge.ollama",side_effect=AssertionError),patch("bridge.battery",return_value=74):
                for q,value in [("battery kitni hai","74%"),("list my open tasks","Sample"),("show my notes","An idea"),("free disk space","GiB")]:
                    out=post("ask",text=q,model="Auto")
                    self.assertIn(value,out["answer"])
                    self.assertEqual(out["source"],"ORION local")
            with patch("bridge.ollama",return_value={"message":{"content":"Test"}}) as mock:
                self.assertEqual(post("ask",text="debug my python code",model="Auto")["source"],"Nemotron")
                self.assertEqual(post("ask",text="tell me a joke",model="Auto",history=[["hello","hi"]])["source"],"Gemma")
                self.assertEqual(mock.call_args.args[1]["messages"][2]["content"],"hi")
                self.assertEqual(post("ask",text="delete my notes",model="Auto")["source"],"Gemma")
                self.assertEqual(post("state")["notes"],["An idea"])
            post("logout")
            self.assertFalse(b.file.exists())
            post("state",403)
            t=b.issue()
            cookie=post("pair",ticket=t).split(";")[0]
            b.issue()
            self.assertFalse(b.file.exists())
            post("state",403)
            b.revoke()
            post("state",403)
        finally:c.close();srv.close()
if __name__=="__main__":unittest.main()


