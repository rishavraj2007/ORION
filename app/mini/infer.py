"""Local stdio worker. No network calls. Only return recognized replies."""
import sys,time,os,json
from pathlib import Path
os.environ.update(HF_HUB_OFFLINE="1",HF_HUB_DISABLE_PROGRESS_BARS="1",TOKENIZERS_PARALLELISM="false")
t0=time.perf_counter()
from examples import prompt,answers,holdout
import torch
from transformers import AutoModelForCausalLM,AutoTokenizer
from safetensors.torch import load_file
root=Path(__file__).resolve().parent
torch.set_num_threads(3)
device="cuda" if torch.cuda.is_available() and torch.cuda.mem_get_info()[0]>1400*2**20 else "cpu"
tok=AutoTokenizer.from_pretrained(root/"base",local_files_only=True)
model=AutoModelForCausalLM.from_pretrained(root/"base",dtype=torch.float16 if device=="cuda" else torch.float32,local_files_only=True)
changes=load_file(root/"tuned.safetensors")
assert set(changes)=={name for name,_ in model.named_parameters() if name.startswith(tuple("model.layers.%d."%i for i in range(24,30)))}
model.load_state_dict(changes,strict=False)
del changes
model.to(device).eval()
tok.padding_side="left"
reverse={a:k for k,a in answers.items()}
@torch.inference_mode()
def predict(queries):
    inp=tok([prompt(q) for q in queries],padding=True,add_special_tokens=False,return_tensors="pt").to(device)
    out=model.generate(**inp,max_new_tokens=42,do_sample=False,temperature=None,top_p=None,top_k=None,pad_token_id=tok.eos_token_id)
    results=tok.batch_decode(out[:,inp.input_ids.shape[1]:],skip_special_tokens=True)
    return [reverse.get(r.strip(),"fallback") for r in results]
if __name__=="__main__":
    if "--bench" in sys.argv:
        print("load",device,round(time.perf_counter()-t0,2),flush=True)
        missed=[]
        for i in range(0,len(holdout),12):
            rows=holdout[i:i+12]
            for (q,k),got in zip(rows,predict([q for q,k in rows])):
                if got!=k:missed.append((q,k,got))
        print("exact",len(holdout)-len(missed),len(holdout),missed,flush=True)
        for s in ["hi mate","who are you","how to connect my phone","what is your name","how are you","show my notes"]:
            start=time.perf_counter()
            print(s,predict([s]),round(time.perf_counter()-start,3),flush=True)
        if device=="cuda":print("peak MiB",torch.cuda.max_memory_allocated()//2**20)
    else:
        for line in sys.stdin:
            try:
                query=json.loads(line)
                label=predict([query])[0]
                print(json.dumps({"label":label}),flush=True)
            except Exception:
                print('{"label":"fallback"}',flush=True)

