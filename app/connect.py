from bridge import *
import segno, subprocess, io, base64, tkinter as tk
from tkinter import messagebox
import re,urllib.request
TS=r"C:\Program Files\Tailscale\tailscale.exe"
def run(*args):
    return json.loads(subprocess.check_output([TS,*args],stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW,timeout=8))
def main():
    root=tk.Tk()
    root.title("ORION Connect")
    dark="#081425";mint="#83f8db"
    root.configure(bg=dark)
    root.resizable(False,False)
    root.iconphoto(True,tk.PhotoImage(file=str(HERE/"icon.png")))
    def label(s,size=11,c="white"):
        widget=tk.Label(root,text=s,font=("Segoe UI",size),bg=dark,fg=c,pady=6)
        widget.pack()
        return widget
    label("O R I O N    /    C O N N E C T",15,mint)
    status=label("Checking private connection…")
    qr=label("",1)
    hint=label("Keep this window open while using your phone.",10)
    root.update()
    proc=None
    try:
        state=run("status","--json")
        if state.get("BackendState")!="Running":raise ValueError("Connect Tailscale first, then reopen ORION Connect.")
        dns=state["Self"]["DNSName"].rstrip(".")
        if not re.fullmatch(r"[a-zA-Z0-9.-]+\.ts\.net",dns):raise ValueError("Check Tailscale MagicDNS.")
        if "8443" in (run("serve","status","--json").get("TCP") or {}):raise ValueError("Port 8443 is already in use. Close the previous ORION Connect window or check Tailscale Serve.")
        host=dns+":8443"
        bridge=Bridge(host)
        server=create_server(bridge,host="127.0.0.1",port=0,threads=5,max_request_body_size=32768,expose_tracebacks=False)
        threading.Thread(target=server.run,daemon=True).start()
        proc=subprocess.Popen([TS,"serve","--https=8443","http://127.0.0.1:"+str(server.effective_port)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        def pair():
            buf=io.BytesIO()
            segno.make("https://"+host+"/#"+bridge.issue(),micro=False,error="m").save(buf,kind="png",scale=5,border=4)
            qr.image=tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
            qr.configure(image=qr.image)
            hint.configure(text="Scan with your Android camera and open in Chrome.\nKeep this QR private. A new code signs out the previous phone.")
        def update():
            if proc.poll() is not None:
                status.configure(text="Private connection stopped. Reopen ORION Connect.")
                qr.configure(image="")
                return
            with bridge.lock:
                left=int(bridge.until-time.monotonic())
                if bridge.session and bridge.expiry>time.time():
                    status.configure(text="Phone remembered   •   Private pairing",fg=mint)
                    hint.configure(text="Close to pause access. Reopen to reconnect without a scan.")
                    qr.configure(image="")
                elif bridge.ticket and left>0:status.configure(text="Pair phone   •   %d:%02d remaining"%divmod(left,60))
                else:
                    qr.configure(image="")
                    status.configure(text="Disconnected")
                    hint.configure(text="Choose New QR to pair your Android phone.")
            root.after(500,update)
        def button(s,fn):
            tk.Button(root,text=s,command=fn,bg=mint,fg=dark,font=("Segoe UI",11,"bold"),bd=0,padx=15,pady=7,width=29).pack(padx=38,pady=5)
        button("New QR",pair)
        button("Disconnect phone",bridge.revoke)
        label("Private HTTPS   /   180 days of inactivity",10,mint)
        if not bridge.session:pair()
        update()
        root.mainloop()
    except Exception as e:
        messagebox.showerror("ORION Connect",str(e) if isinstance(e,ValueError) else "Check Tailscale and your ORION installation, then try again.")
    finally:
        if proc and proc.poll() is None:proc.terminate()
if __name__=="__main__":main()

