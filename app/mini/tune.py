import os,sys,time,json,random
from pathlib import Path
os.environ.update(HF_HUB_OFFLINE="1",HF_HUB_DISABLE_PROGRESS_BARS="1",TOKENIZERS_PARALLELISM="false")
from examples import *
import torch
from transformers import AutoModelForCausalLM,AutoTokenizer
from safetensors.torch import save_file
root=Path(__file__).resolve().parent
torch.set_num_threads(3)
torch.manual_seed(38)
random.seed(38)
assert torch.cuda.is_available()
device="cuda"
tok=AutoTokenizer.from_pretrained(root/"base",local_files_only=True)
model=AutoModelForCausalLM.from_pretrained(root/"base",dtype=torch.bfloat16,local_files_only=True).to(device)
model.requires_grad_(False)
for layer in model.model.layers[-6:]:
    layer.float().requires_grad_(True)
params={k:v for k,v in model.named_parameters() if v.requires_grad}
print(len(train),len(holdout),sum(p.numel() for p in params.values()),flush=True)
opt=torch.optim.AdamW(list(params.values()),lr=.00022,fused=True)
def ids(s):return tok.encode(s,add_special_tokens=False)
def batch(rows):
    seq=[];targets=[]
    for q,k in rows:
        pre=ids(prompt(q));a=ids(answers[k])+[tok.eos_token_id]
        seq.append(pre+a[:-1]);targets.append([-100]*(len(pre)-1)+a)
    def packed(v,pad):
        n=max(map(len,v))
        return torch.tensor([a+[pad]*(n-len(a)) for a in v],device=device)
    return packed(seq,tok.eos_token_id),packed(targets,-100)
@torch.no_grad()
def evaluate():
    model.eval()
    with torch.autocast(device,dtype=torch.bfloat16):
        x,y=batch(holdout)
        hidden=model.model(x,use_cache=False).last_hidden_state
        pred=model.lm_head(hidden[y!=-100]).argmax(-1)
        result=y.clone()
        result[y!=-100]=pred
        return int((result==y).all(-1).sum()),round(float((pred==y[y!=-100]).float().mean()),4)
print("before",evaluate(),flush=True)
start=time.time()
for epoch in range(6):
    random.shuffle(train)
    model.eval()  # no dropout, gradients still enabled for the final blocks
    losses=[]
    if epoch==4:opt.param_groups[0]["lr"]=.000065
    for idx in range(0,len(train),24):
        x,y=batch(train[idx:idx+24])
        with torch.autocast(device,dtype=torch.bfloat16):
            hidden=model.model(x,use_cache=False).last_hidden_state
            logits=model.lm_head(hidden[y!=-100])
            loss=torch.nn.functional.cross_entropy(logits.float(),y[y!=-100])
        opt.zero_grad(set_to_none=True)
        loss.backward()
        torch.nn.utils.clip_grad_norm_(list(params.values()),1.0)
        opt.step()
        losses.append(loss.detach())
    print(epoch+1,round(float(torch.stack(losses).mean()),4),evaluate(),round(time.time()-start,1),torch.cuda.max_memory_allocated()//2**20,flush=True)
    if not torch.isfinite(loss):raise RuntimeError("Non-finite loss")
save_file({k:v.detach().bfloat16().cpu().contiguous() for k,v in params.items()},root/"tuned.safetensors")


