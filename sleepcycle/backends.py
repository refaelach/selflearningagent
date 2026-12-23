"""GPU-box backends: generation, loss scoring and LoRA training (Hugging Face + PEFT).

Ported from zero-day-proof `rig/model/backends.py`: the same single-residency loader, random
low-rank expert, batched generation, dynamic padding, and the same training: a FRESH LoRA from
the base model on every call, loss on the full sequence, fixed steps (paper Table 5). Additions
for this project:

- `preflight()` checks the model's architecture before anything runs on the GPU.
- `loss_many()` scores examples under the current model (completion-only loss): the importance
  signal for dream selection, a cheap stand-in for the paper's per-dream gradient.
- Models load from local files first (offline, as the original) and download only if the cache
  is empty; `train_lora` logs every step between the load and the first optimizer step, and
  returns None on zero examples instead of crashing.

torch / transformers / peft are imported inside functions, so the rest of the package (and the
test suite) runs without them.
"""
import json
import os
import time
from dataclasses import dataclass, field
from typing import Optional

from .config import DEFAULT, ModelConfig

os.environ.setdefault("PYTORCH_CUDA_ALLOC_CONF", "expandable_segments:True")


def log(msg: str):
    print(f"      [{time.strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------- pure helpers (unit-tested without torch) ----------

def resolve_max_steps(n_examples: int, epochs: float, effective_batch: int) -> int:
    """Replay every example `epochs` times: steps = epochs * ceil(n / effective_batch)."""
    per_epoch = max(1, -(-max(n_examples, 1) // max(1, effective_batch)))
    return max(1, int(round(epochs * per_epoch)))


def batch_plan(effective_batch: int, micro: int) -> tuple:
    """(micro, grad_accum) with micro * grad_accum == effective_batch (clamped)."""
    eff = max(1, int(effective_batch))
    micro = max(1, min(int(micro or 1), eff))
    return micro, max(1, eff // micro)


def token_micro(micro: int, longest: int, budget: int) -> int:
    """Rows per micro-batch so that rows x longest row stays within the token budget (>= 1)."""
    if budget <= 0 or longest <= 0:
        return max(1, int(micro or 1))
    return max(1, min(int(micro or 1), budget // longest))


def looping(rows: list, least: int = 160, times: int = 4) -> bool:
    """Do these tokens end in one piece said over and over (at least `times` times and `least`
    tokens)? A reply that got there never comes back: greedy text repeats itself for good."""
    for p in range(1, 121):
        n = p * max(times, -(-least // p))
        if n <= len(rows) and rows[-n:-p] == rows[-n + p:]:
            return True
    return False


def shared_start(a: list, b: list) -> int:
    """How many tokens two prompts share from the start."""
    n = min(len(a), len(b))
    if a[:n] == b[:n]:
        return n
    lo, hi = 0, n                             # a[:lo] == b[:lo], a[:hi] != b[:hi]
    while hi - lo > 1:
        mid = (lo + hi) // 2
        lo, hi = (mid, hi) if a[lo:mid] == b[lo:mid] else (lo, mid)
    return lo


def pack(lengths: list, max_rows: int, budget: int) -> list:
    """Rows of one update cut into GPU passes: longest first, at most max_rows a pass, and rows x
    longest row within the token budget. [[row index, ...], ...]"""
    out = []
    for i in sorted(range(len(lengths)), key=lambda i: -lengths[i]):
        cur = out[-1] if out else None
        if cur and len(cur) < max_rows and (len(cur) + 1) * lengths[cur[0]] <= budget:
            cur.append(i)
        else:
            out.append([i])
    return out


def mask_prompt(input_ids: list, prompt_len: int) -> list:
    """Labels for completion-only loss: -100 over the prompt tokens."""
    n = min(max(prompt_len, 0), len(input_ids))
    return [-100] * n + list(input_ids[n:])


def pad_rows(batch: list, pad_id: int) -> dict:
    """Right-pad to the batch's own longest row; labels pad with -100."""
    m = max((len(r["input_ids"]) for r in batch), default=0)
    out = {"input_ids": [], "attention_mask": [], "labels": []}
    for r in batch:
        n = m - len(r["input_ids"])
        out["input_ids"].append(list(r["input_ids"]) + [pad_id] * n)
        out["attention_mask"].append(list(r["attention_mask"]) + [0] * n)
        out["labels"].append(list(r["labels"]) + [-100] * n)
    return out


def chat(system: str, prompt: str, completion: Optional[str] = None) -> list:
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": prompt}]
    if completion is not None:
        msgs.append({"role": "assistant", "content": completion})
    return msgs


# ---------- model residency ----------

_LIVE = {"key": None, "model": None, "tok": None}


def _free_live():
    _PREFIXES.clear()
    if _LIVE["model"] is not None:
        _LIVE.update(key=None, model=None, tok=None)
        try:
            import gc
            import torch
            gc.collect()
            torch.cuda.empty_cache()
        except Exception:
            pass


class Prefixes:
    """What the model already read, kept for the next prompt that starts the same way. An agent's
    prompt is ~18,000 tokens of role, notes and tool list, the same from one request to the next;
    reading it took 9 of each reply's 11 seconds. Only the tokens after the shared start are read.
    A few prompts are kept (the exam has several questions open at once), the least used goes.
    Emptied whenever the weights may change, or the memory is needed for something else."""
    MIN = 1024                                # shorter prompts are read afresh

    def __init__(self, slots: int = 3):
        self.slots, self.kept = slots, []     # [(token ids, transformers cache)], newest last

    def clear(self):
        self.kept = []

    def take(self, ids: list):
        """(a cache cut to the start it shares with ids, its length), out of the store; or
        (None, 0). At least one token is always left to read."""
        n, best = 0, None
        for k, (old, _) in enumerate(self.kept):
            m = min(shared_start(old, ids), len(ids) - 1)
            if m > n:
                n, best = m, k
        if n < self.MIN:
            return None, 0
        old, cache = self.kept[best]
        # Another conversation that only shares the first part keeps its own copy, if there is room.
        if n < len(old) // 2 and len(self.kept) < self.slots:
            return None, 0
        self.kept.pop(best)
        cache.crop(n)
        return cache, n

    def put(self, ids: list, cache):
        if len(ids) >= self.MIN:
            self.kept = (self.kept + [(ids, cache)])[-self.slots:]


_PREFIXES = Prefixes()


def _pretrained(cls, model_id, **kw):
    """Load from the local cache only (offline, as the original); download only on a cache miss.

    A partial cache (e.g. only config.json, fetched by preflight) does not raise OSError: the
    tokenizer then fails inside transformers with AttributeError. Any local failure downloads."""
    try:
        return cls.from_pretrained(model_id, local_files_only=True, **kw)
    except Exception as e:
        log(f"{model_id} not in the local cache ({type(e).__name__}); downloading")
        return cls.from_pretrained(model_id, **kw)


# Mistral Small 3.x (V7-Tekken) prompt format. Used for every Mistral model, not only repos that
# ship no template: the repo templates refuse roles that do not alternate user/assistant, and the
# agent's chats hold tool results. The tool list ('tools') and tool results ('tool') arrive ready
# made in Mistral's own markers from hermes_format.to_mistral and are printed as they are.
MISTRAL_TEMPLATE = (
    "{{ bos_token }}{% for m in messages %}"
    "{% if m['role'] == 'system' %}[SYSTEM_PROMPT]{{ m['content'] }}[/SYSTEM_PROMPT]"
    "{% elif m['role'] == 'user' %}[INST]{{ m['content'] }}[/INST]"
    "{% elif m['role'] in ('tool', 'tools') %}{{ m['content'] }}"
    "{% elif m['role'] == 'assistant' %}{{ m['content'] }}{{ eos_token }}{% endif %}"
    "{% endfor %}")


def _tokenizer(model_id):
    from transformers import AutoTokenizer
    kw = {}
    if model_id.lower().startswith("mistralai/"):
        kw["fix_mistral_regex"] = True    # known bad pre-tokenizer regex in these repos
    tok = _pretrained(AutoTokenizer, model_id, **kw)
    if "mistral" in model_id.lower():
        own = getattr(tok, "chat_template", None)
        if own and os.environ.get("SLEEP_TEMPLATE_DUMP"):    # kept for later inspection
            with open(os.environ["SLEEP_TEMPLATE_DUMP"], "w", encoding="utf-8") as f:
                f.write(own if isinstance(own, str) else json.dumps(own))
        tok.chat_template = MISTRAL_TEMPLATE
    if tok.pad_token is None:
        tok.pad_token = tok.eos_token
    return tok


def scale_adapter(path: str, factor: float) -> None:
    """Set a saved LoRA adapter to `factor` of its strength: its alpha is scaled, its weights are
    left as they are."""
    p = os.path.join(path, "adapter_config.json")
    with open(p, encoding="utf-8") as f:
        c = json.load(f)
    c["lora_alpha"] = c["lora_alpha"] * factor
    with open(p, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=2)


def learned(losses: list, floor: float) -> bool:
    """True once the last 3 steps' mean loss is under the floor (0 = never)."""
    return floor > 0 and len(losses) >= 3 and sum(losses[-3:]) / 3 < floor


def native_format_check(cfg) -> str:
    """On the box: the same short tool chat rendered by our template and by the model repo's own
    one. "" when they match (or the model has no native format here), else both texts."""
    if getattr(cfg, "tool_format", "hermes") != "mistral":
        return ""
    from .hermes_format import to_mistral
    from transformers import AutoTokenizer
    own = _pretrained(AutoTokenizer, cfg.model_id, fix_mistral_regex=True)
    tools = [{"type": "function", "function": {"name": "inbox", "description": "Read mail.",
                                               "parameters": {"type": "object", "properties": {}}}}]
    call = {"id": "call00100", "type": "function",
            "function": {"name": "inbox", "arguments": json.dumps({"unread": True})}}
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "Mail?"},
            {"role": "assistant", "content": "", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "call00100", "content": "{}"},
            {"role": "assistant", "content": "None."}, {"role": "user", "content": "Again."}]
    theirs = own.apply_chat_template(msgs, tools=tools, tokenize=False)
    ours = _tokenizer(cfg.model_id).apply_chat_template(to_mistral(msgs, tools), tokenize=False)
    return "" if ours == theirs else f"ours:   {ours!r}\ntheirs: {theirs!r}"


def _swap_adapter(model, had_adapter: bool, adapter_path):
    """Change the adapter on the resident base model, no reload from disk. unload() removes the
    LoRA layers WITHOUT merging, so the base weights are untouched."""
    _PREFIXES.clear()
    if had_adapter:
        model = model.unload()
        try:
            del model.peft_config
        except AttributeError:
            pass
    if adapter_path:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter_path)
    model.eval()
    return model


def _fingerprint(model, tok):
    """The base model's next-word scores on a fixed line: must be the same after a training."""
    import torch
    ids = tok("The office opens at eight and the meeting is on", return_tensors="pt")["input_ids"]
    with torch.no_grad():
        return model(input_ids=ids.to(next(model.parameters()).device)).logits[0, -1].float().cpu()


def _take_live(cfg):
    """(base model, tokenizer, its fingerprint) for a training, lent out of _LIVE. Loads it only
    when it is not resident."""
    model, tok = _load(cfg.model_id, None, quant4=True)
    _PREFIXES.clear()
    mark = _fingerprint(model, tok)
    _LIVE.update(key=None, model=None, tok=None)
    return model, tok, mark


def _give_back(cfg, peft_model, tok, mark, use_cache) -> bool:
    """Undo a training's changes to the lent base model (LoRA layers off WITHOUT merging, hooks and
    checkpointing off) and make it resident again. If it no longer answers exactly as before, it is
    not kept: the next use loads it afresh."""
    import torch
    base = peft_model.unload()
    try:
        del base.peft_config
    except AttributeError:
        pass
    base.gradient_checkpointing_disable()
    base.disable_input_require_grads()
    base.config.use_cache = use_cache
    base.eval()
    now = _fingerprint(base, tok)
    if not torch.allclose(now, mark, atol=1e-3, rtol=1e-3):
        log(f"LoRA: base model changed by the training (max {(now - mark).abs().max():.4f}): reloading")
        return False
    _LIVE.update(key=(cfg.model_id, None, True), model=base, tok=tok)
    log("LoRA: base model unchanged, kept loaded")
    return True


def split_thinking(text: str) -> str:
    """A reasoning model's answer: whatever follows its last </think>. Thinking that never
    closed (out of room) is no answer at all, so the caller falls back to 'no change'."""
    if "</think>" in text:
        return text.rsplit("</think>", 1)[1].strip()
    if "<think>" in text:
        return ""
    return text.strip()


def _decode(tok, ids, thinks: bool = False) -> str:
    """Decoded reply. Thinking tags may be special tokens, so they are looked for before the
    special tokens are dropped. For a reasoning model (thinks) the chat template may open the
    <think> itself, so a reply with no closing tag is unfinished thinking: no answer."""
    raw = tok.decode(ids, skip_special_tokens=False)
    if thinks and "</think>" not in raw:
        return ""
    if "<think>" in raw or "</think>" in raw:
        raw = split_thinking(raw)
        for t in tok.all_special_tokens:
            raw = raw.replace(t, "")
        return raw.strip()
    return tok.decode(ids, skip_special_tokens=True).strip()


def reply_text(tok, ids) -> str:
    """A chat reply without special tokens, except a native [TOOL_CALLS] marker (Mistral), which
    hermes_format.parse_reply reads as a tool call."""
    raw = tok.decode(ids, skip_special_tokens=False)
    if "[TOOL_CALLS]" not in raw:
        return tok.decode(ids, skip_special_tokens=True).strip()
    for t in tok.all_special_tokens:
        if t != "[TOOL_CALLS]":
            raw = raw.replace(t, "")
    return raw.strip()


def _model_class(model_id):
    """Text-only checkpoints load as causal LMs; Mistral Small 3.x ships with a vision tower and
    loads as an image-text-to-text model, used here with text only."""
    from transformers import AutoModelForCausalLM
    try:
        from transformers import AutoConfig
        archs = " ".join(getattr(AutoConfig.from_pretrained(model_id), "architectures", None)
                         or [])
    except Exception:            # no config to read: the usual causal LM
        archs = ""
    if "ConditionalGeneration" in archs:
        from transformers import AutoModelForImageTextToText
        return AutoModelForImageTextToText
    return AutoModelForCausalLM


def _load(model_id, adapter_path=None, quant4=False, quant8=False):
    key = (model_id, adapter_path, quant4) + (("8bit",) if quant8 else ())
    if _LIVE["key"] == key:
        return _LIVE["model"], _LIVE["tok"]
    if (_LIVE["model"] is not None and _LIVE["key"][0] == model_id
            and _LIVE["key"][2:] == key[2:]):          # same model, same quantization
        t0 = time.time()
        model = _swap_adapter(_LIVE["model"], bool(_LIVE["key"][1]), adapter_path)
        _LIVE.update(key=key, model=model)
        log(f"adapter swap -> {os.path.basename(adapter_path) if adapter_path else 'base'} "
            f"({time.time() - t0:.0f}s)")
        return model, _LIVE["tok"]
    _free_live()
    import torch
    t0 = time.time()
    log(f"loading {model_id}" + (f" + {os.path.basename(adapter_path)}" if adapter_path else "")
        + (" (4-bit)" if quant4 else " (8-bit)" if quant8 else ""))
    tok = _tokenizer(model_id)
    kw = {"torch_dtype": torch.bfloat16, "device_map": "auto"}
    if quant4:
        from transformers import BitsAndBytesConfig
        kw["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
            bnb_4bit_compute_dtype=torch.bfloat16)
    elif quant8:
        from transformers import BitsAndBytesConfig
        kw["quantization_config"] = BitsAndBytesConfig(load_in_8bit=True)
    model = _pretrained(_model_class(model_id), model_id, **kw)
    if adapter_path:
        from peft import PeftModel
        model = PeftModel.from_pretrained(model, adapter_path)
    model.eval()
    _LIVE.update(key=key, model=model, tok=tok)
    log(f"model ready ({time.time() - t0:.0f}s)")
    return model, tok


def preflight(cfg: ModelConfig = DEFAULT) -> dict:
    """Stop early if the checkpoint isn't the architecture the LoRA setup was built for."""
    from transformers import AutoConfig
    mc = AutoConfig.from_pretrained(cfg.model_id)
    archs = list(getattr(mc, "architectures", None) or [])
    if cfg.expected_architecture not in archs:
        raise SystemExit(f"preflight: {cfg.model_id} is {archs}, expected "
                         f"{cfg.expected_architecture}. LoRA targets may not match; stopping.")
    info = {"model_id": cfg.model_id, "architectures": archs,
            "layers": getattr(mc, "num_hidden_layers", None),
            "hidden": getattr(mc, "hidden_size", None)}
    log(f"preflight ok: {info}")
    return info


# ---------- random low-rank expert (paper §3.4) ----------

def apply_random_expert(model, seed: int, rank: int, scale: float, layer_frac: float):
    """Add a random low-rank delta A@B to a random subset of FFN matrices, scaled relative to
    each matrix's own norm, so it nudges the model rather than breaking it. Returns undo data."""
    import random as _random
    import torch
    g = torch.Generator(device="cpu").manual_seed(int(seed))
    pick = _random.Random(int(seed))
    if _quantized(model):
        return _expert_hooks(model, g, pick, rank, scale, layer_frac)
    ffn = [p for n, p in model.named_parameters()
           if p.ndim == 2 and "weight" in n and "mlp" in n and "lora" not in n]
    chosen = [p for p in ffn if pick.random() < layer_frac] or ffn[:1]
    deltas = []
    for p in chosen:
        out_f, in_f = p.shape
        a = torch.randn(out_f, rank, generator=g).to(p.device, p.dtype)
        b = torch.randn(rank, in_f, generator=g).to(p.device, p.dtype)
        d = a @ b
        dn = d.norm()
        if dn > 0:
            d = d * (scale * p.norm() / dn)
        with torch.no_grad():
            p.add_(d)
        deltas.append((p, d))
    return deltas


def _quantized(model) -> bool:
    return bool(getattr(model, "is_loaded_in_4bit", False) or getattr(model, "is_loaded_in_8bit", False)
                or getattr(getattr(model, "base_model", None), "is_loaded_in_4bit", False))


def _expert_hooks(model, g, pick, rank, scale, layer_frac):
    """The same random low-rank expert for a 4-bit model, whose packed weights cannot be added
    to: a forward hook adds x @ (A @ B)^T to the chosen FFN layers' output, scaled against the
    dequantized weight's norm. Undo = remove the hooks."""
    import torch
    ffn = [(n, m) for n, m in model.named_modules()
           if "mlp" in n and "lora" not in n and not list(m.children())
           and hasattr(m, "in_features") and hasattr(m, "weight")]
    chosen = [m for _, m in ffn if pick.random() < layer_frac] or [m for _, m in ffn[:1]]
    hooks = []
    for m in chosen:
        w = m.weight
        if getattr(w, "quant_state", None) is not None:
            import bitsandbytes.functional as bnbf
            wn = bnbf.dequantize_4bit(w.data, w.quant_state).float().norm()
        else:
            wn = w.float().norm()
        out_f, in_f = m.out_features, m.in_features
        a = torch.randn(out_f, rank, generator=g).to(w.device, torch.bfloat16)
        b = torch.randn(rank, in_f, generator=g).to(w.device, torch.bfloat16)
        dn = (a.float() @ b.float()).norm()
        c = float(scale * wn / dn) if dn > 0 else 0.0

        def hook(mod, inp, out, a=a, b=b, c=c):
            x = inp[0]
            return out + ((x.to(b.dtype) @ b.T) @ a.T).to(out.dtype) * c
        hooks.append(("hook", m.register_forward_hook(hook)))
    return hooks


def remove_expert(deltas):
    import torch
    with torch.no_grad():
        for p, d in deltas:
            if p == "hook":
                d.remove()
            else:
                p.sub_(d)


# ---------- generator ----------

def drop_from_cache(model_id: str):
    """Free the GPU and delete a model's downloaded files (two 24B models don't fit the disk)."""
    import shutil
    if _LIVE["key"] and _LIVE["key"][0] == model_id:
        _free_live()
    home = os.environ.get("HF_HOME", os.path.expanduser("~/.cache/huggingface"))
    path = os.path.join(home, "hub", "models--" + model_id.replace("/", "--"))
    shutil.rmtree(path, ignore_errors=True)
    log(f"dropped {model_id} from the GPU and the disk")


@dataclass
class HFGenerator:
    cfg: ModelConfig = DEFAULT
    adapter_path: Optional[str] = None
    model_id: Optional[str] = None     # another model than cfg.model_id (the organizer)
    quant4: bool = False
    quant8: bool = False               # 8-bit instead (a 24B model needs about 26 GB)
    thinks: bool = False               # a reasoning model: keep only what follows </think>

    def _model(self):
        quant4 = self.quant4 or (not self.model_id or self.model_id == self.cfg.model_id) \
            and getattr(self.cfg, "load_4bit", False) and not self.quant8
        return _load(self.model_id or self.cfg.model_id, self.adapter_path, quant4, self.quant8)

    def generate_many(self, system: str, prompts: list, max_new_tokens: int = 512,
                      temperature: float = 0.0, expert_seed: Optional[int] = None) -> list:
        """One batched forward over `prompts` (left-padded). With expert_seed, one random
        low-rank expert is mixed in for the whole batch, then removed."""
        if not prompts:
            return []
        model, tok = self._model()
        _PREFIXES.clear()                        # a batch needs the room
        import torch
        texts = [tok.apply_chat_template(chat(system, p), add_generation_prompt=True,
                                         tokenize=False) for p in prompts]
        side, tok.padding_side = tok.padding_side, "left"
        try:
            enc = tok(texts, return_tensors="pt", padding=True,
                      add_special_tokens=False).to(model.device)
        finally:
            tok.padding_side = side
        enc.pop("token_type_ids", None)          # some tokenizers add it; generate() refuses it
        n_in = enc["input_ids"].shape[1]
        s = self.cfg.sleep
        deltas = (apply_random_expert(model, expert_seed, s.expert_rank, s.expert_scale,
                                      s.expert_layer_frac) if expert_seed else None)
        t0 = time.time()
        try:
            with torch.no_grad():
                out = model.generate(**enc, max_new_tokens=max_new_tokens,
                                     do_sample=temperature > 0,
                                     temperature=max(temperature, 1e-5),
                                     pad_token_id=tok.pad_token_id)
        finally:
            if deltas:
                remove_expert(deltas)
        log(f"generated {len(prompts)} x <= {max_new_tokens} tok ({time.time() - t0:.0f}s, "
            f"expert={'on' if expert_seed else 'off'})")
        return [_decode(tok, row[n_in:], self.thinks) for row in out]

    def complete(self, messages: list, max_new_tokens: int = 512,
                 temperature: float = 0.0) -> tuple:
        """One multi-turn completion. Returns (text, prompt_tokens, completion_tokens)."""
        model, tok = self._model()
        import torch
        ids = tok.apply_chat_template(messages, add_generation_prompt=True,
                                      return_tensors="pt").to(model.device)
        rows = ids[0].tolist()
        cache, _ = _PREFIXES.take(rows)

        start = ids.shape[1]

        def stuck(rows, scores, **kw):           # looked at every 32 tokens: end an endless reply
            n = rows.shape[1] - start
            done = n >= 160 and n % 32 == 0 and looping(rows[0, -600:].tolist()
                                                        if n > 600 else rows[0, start:].tolist())
            if done:
                log(f"a reply that only repeated itself was ended after {n} tokens")
            return torch.full((rows.shape[0],), done, dtype=torch.bool, device=rows.device)

        def reply(cache):
            with torch.no_grad():
                return model.generate(ids, attention_mask=torch.ones_like(ids),
                                      past_key_values=cache, use_cache=True,
                                      max_new_tokens=max_new_tokens, do_sample=temperature > 0,
                                      temperature=max(temperature, 1e-5),
                                      stopping_criteria=StoppingCriteriaList([stuck]),
                                      pad_token_id=tok.pad_token_id)
        from transformers import DynamicCache, StoppingCriteriaList
        cache = cache if cache is not None else DynamicCache()
        try:
            out = reply(cache)
        except torch.cuda.OutOfMemoryError:      # the kept prompts took the room: read it all
            log("out of memory with kept prompts: reading the whole prompt again")
            _PREFIXES.clear()
            cache = None
            torch.cuda.empty_cache()
            cache = DynamicCache()
            out = reply(cache)
        _PREFIXES.put(out[0][:cache.get_seq_length()].tolist(), cache)
        new = out[0][ids.shape[1]:]
        return reply_text(tok, new), ids.shape[1], len(new)

    def loss_many(self, examples: list) -> list:
        """Mean per-token loss on each example's completion under this model."""
        model, tok = self._model()
        import torch
        losses = []
        for ex in examples:
            row = encode_example(tok, ex, self.cfg.train.max_seq_len)
            ids = torch.tensor([row["input_ids"]], device=model.device)
            labels = torch.tensor([row["labels"]], device=model.device)
            with torch.no_grad():
                losses.append(float(model(input_ids=ids, labels=labels).loss))
        return losses


@dataclass
class BedrockGenerator:
    """A hosted organizer model on Amazon Bedrock, called with the Anthropic SDK. Same
    generate_many() as HFGenerator; a batch's prompts go out in parallel. Credentials come from
    the machine's AWS role. Tries the Messages endpoint (bedrock-mantle) first and falls back to
    bedrock-runtime with a cross-region profile if that fails on the first call."""
    model_id: str = "anthropic.claude-haiku-5-5"
    region: str = "us-east-1"
    effort: str = "low"
    think_room: int = 2048        # thinking counts against max_tokens
    usage: dict = field(default_factory=lambda: {"calls": 0, "input": 0, "output": 0, "errors": 0})
    _client: object = None
    _model: str = ""

    def _connect(self):
        import anthropic
        tries = [(lambda: anthropic.AnthropicBedrockMantle(aws_region=self.region, max_retries=8),
                  self.model_id),
                 (lambda: anthropic.AnthropicBedrock(aws_region=self.region, max_retries=8),
                  "global." + self.model_id)]
        last = None
        for make, mid in tries:
            try:
                c = make()
                self._ask(c, mid, "", "Reply with the word OK.", 16)
                self._client, self._model = c, mid
                log(f"bedrock organizer: {type(c).__name__} {mid}")
                return
            except Exception as e:          # noqa: BLE001 - try the next endpoint
                last = e
                log(f"bedrock {mid}: {type(e).__name__}: {str(e)[:200]}")
        raise RuntimeError(f"no Bedrock endpoint answered: {last}")

    def _ask(self, client, model, system, prompt, n):
        kw = dict(model=model, max_tokens=n + (self.think_room if self.effort else 0),
                  messages=[{"role": "user", "content": prompt}])
        if self.effort:
            kw["output_config"] = {"effort": self.effort}
        if system:
            kw["system"] = system
        r = client.messages.create(**kw)
        self.usage["calls"] += 1
        self.usage["input"] += r.usage.input_tokens
        self.usage["output"] += r.usage.output_tokens
        if r.stop_reason == "refusal":
            return ""
        return "".join(b.text for b in r.content if b.type == "text").strip()

    def generate_many(self, system: str, prompts: list, max_new_tokens: int = 512,
                      temperature: float = 0.0, expert_seed: Optional[int] = None) -> list:
        if not prompts:
            return []
        if self._client is None:
            self._connect()
        from concurrent.futures import ThreadPoolExecutor

        def one(p):
            try:
                return self._ask(self._client, self._model, system, p, max_new_tokens)
            except Exception as e:          # noqa: BLE001 - one failed answer is "no answer"
                self.usage["errors"] += 1
                log(f"bedrock error: {type(e).__name__}: {str(e)[:200]}")
                return ""
        t0 = time.time()
        with ThreadPoolExecutor(max_workers=min(16, len(prompts))) as ex:
            out = list(ex.map(one, prompts))
        log(f"bedrock {len(prompts)} x <= {max_new_tokens} tok ({time.time() - t0:.0f}s)")
        return out


def organizer_generator(cfg: ModelConfig, org):
    """The organizer's generator for an OrganizerConfig with a model_id."""
    if org.api == "bedrock":
        return BedrockGenerator(model_id=org.model_id, effort=org.effort)
    return HFGenerator(cfg=cfg, model_id=org.model_id, quant4=org.load_4bit and not org.load_8bit,
                       quant8=org.load_8bit, thinks=org.think_tokens > 0)


def example_messages(ex: dict, with_completion: bool = True) -> list:
    """The chat for one training example: {"system","prompt","completion"}, or a tool-practice
    example that carries its whole prefix in "messages" (toolpractice.py)."""
    if ex.get("messages"):
        msgs = [dict(m) for m in ex["messages"]]
        if with_completion:
            msgs.append({"role": "assistant", "content": ex["completion"]})
        return msgs
    return chat(ex["system"], ex["prompt"], ex["completion"] if with_completion else None)


def encode_example(tok, ex: dict, max_len: int) -> dict:
    prompt_text = tok.apply_chat_template(example_messages(ex, False),
                                          add_generation_prompt=True, tokenize=False)
    full_text = tok.apply_chat_template(example_messages(ex), tokenize=False)
    p_ids = tok(prompt_text, add_special_tokens=False)["input_ids"]
    ids = tok(full_text, add_special_tokens=False)["input_ids"][:max_len]
    return {"input_ids": ids, "attention_mask": [1] * len(ids),
            "labels": mask_prompt(ids, len(p_ids)), "length": len(ids)}


def encode_full(tok, ex: dict, max_len: int) -> dict:
    """Training row with loss on the full sequence (orig): labels = input_ids."""
    text = tok.apply_chat_template(example_messages(ex), tokenize=False)
    ids = tok(text, add_special_tokens=False, truncation=True, max_length=max_len)["input_ids"]
    return {"input_ids": ids, "attention_mask": [1] * len(ids), "labels": list(ids),
            "length": len(ids)}


def train_steps(t, n_examples: int) -> int:
    """Fixed t.train_steps (orig default), or a size-adaptive count when t.train_epochs > 0,
    at most t.max_train_steps when that is set."""
    if t.train_epochs and n_examples > 0:
        n = resolve_max_steps(n_examples, t.train_epochs, t.effective_batch_size)
        cap = getattr(t, "max_train_steps", 0)
        return min(n, cap) if cap else n
    return t.train_steps


# ---------- trainer ----------

@dataclass
class HFTrainer:
    cfg: ModelConfig = DEFAULT

    def train_lora(self, examples: list, out_dir: str) -> Optional[str]:
        """A FRESH LoRA from the base model on {"system","prompt","completion"} examples (orig:
        never continues an old adapter; the caller passes everything kept so far). Returns the
        adapter path, or None when there is nothing to train on."""
        if not examples:
            log("LoRA: 0 examples, nothing to train")
            return None
        lend = bool(self.cfg.load_4bit and getattr(self.cfg, "train_on_live", True))
        if not lend:
            _free_live()
        import torch
        log("LoRA: importing training libraries")
        from datasets import Dataset
        from peft import LoraConfig, get_peft_model
        from transformers import (AutoModelForCausalLM, Trainer, TrainerCallback,
                                  TrainingArguments)
        t = self.cfg.train
        mark, use_cache = None, True
        if lend:                             # the same 4-bit model the agent answers with
            model, tok, mark = _take_live(self.cfg)
            use_cache = getattr(model.config, "use_cache", True)
        else:
            tok = _tokenizer(self.cfg.model_id)
            log("LoRA: loading base model" + (" (4-bit, QLoRA)" if self.cfg.load_4bit else ""))
            kw_m = {"torch_dtype": torch.bfloat16, "device_map": "auto"}
            if self.cfg.load_4bit:
                from transformers import BitsAndBytesConfig
                kw_m["quantization_config"] = BitsAndBytesConfig(
                    load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                    bnb_4bit_compute_dtype=torch.bfloat16)
            cls = AutoModelForCausalLM if not self.cfg.load_4bit else _model_class(self.cfg.model_id)
            model = _pretrained(cls, self.cfg.model_id, **kw_m)
        log("LoRA: wrapping with a fresh adapter")
        targets = getattr(t, "lora_target_regex", "") or list(t.lora_targets)
        model = get_peft_model(model, LoraConfig(
            r=t.lora_rank, lora_alpha=t.lora_alpha, target_modules=targets,
            lora_dropout=0.0, bias="none", task_type="CAUSAL_LM"))
        model.config.use_cache = False
        model.enable_input_require_grads()
        log("LoRA: tokenizing")
        encode = encode_example if t.loss_on == "completion" else encode_full
        rows = [encode(tok, ex, t.max_seq_len) for ex in examples]
        ds = Dataset.from_list(rows)
        longest = max((r["length"] for r in rows), default=0)
        budget = getattr(t, "train_token_budget", 0)
        micro, accum = batch_plan(t.effective_batch_size, token_micro(
            t.train_micro_batch, longest, budget))
        # One long row made every pass a single row (32 passes an update). Instead an update's rows
        # are packed: long ones alone, short ones together. Same rows, same loss, fewer passes.
        packed = micro < min(t.train_micro_batch, t.effective_batch_size) and budget > 0
        if packed:
            micro, accum = t.effective_batch_size, 1
        steps = train_steps(t, len(rows))
        import inspect
        kw = dict(output_dir=out_dir, per_device_train_batch_size=micro,
                  gradient_accumulation_steps=accum, learning_rate=t.learning_rate,
                  max_steps=steps, bf16=True, logging_steps=1, save_strategy="no",
                  report_to=[], disable_tqdm=True, gradient_checkpointing=t.grad_checkpoint,
                  gradient_checkpointing_kwargs=({"use_reentrant": False}
                                                 if t.grad_checkpoint else None))
        ok = set(inspect.signature(TrainingArguments.__init__).parameters)
        for k, v in dict(group_by_length=True, length_column_name="length",
                         remove_unused_columns=False, dataloader_num_workers=0,
                         tf32=torch.cuda.is_available()).items():
            if k in ok:
                kw[k] = v
        pad_id = tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id

        def collate(batch):
            return {k: torch.tensor(v) for k, v in pad_rows(batch, pad_id).items()}

        class Packed(Trainer):
            def training_step(self, model, inputs, *a, **k):
                model.train()
                inputs = self._prepare_inputs(inputs)
                sizes = inputs["attention_mask"].sum(1).tolist()
                n = (inputs["labels"] != -100).sum()      # the mean is over the update's tokens
                total = 0.0
                for rows in pack(sizes, t.train_micro_batch, budget):
                    part = {key: v[rows, :sizes[rows[0]]] for key, v in inputs.items()}
                    with self.compute_loss_context_manager():
                        loss = self.compute_loss(model, part, num_items_in_batch=n)
                    self.accelerator.backward(loss)
                    total = total + loss.detach()
                return total

        losses = []

        class Beat(TrainerCallback):
            def on_step_end(self, args, state, control, **_):
                h = state.log_history[-1] if state.log_history else {}
                log(f"  step {state.global_step}/{state.max_steps} loss={h.get('loss', '?')}")

            def on_log(self, args, state, control, logs=None, **_):
                if "loss" in (logs or {}):
                    losses.append(float(logs["loss"]))
                    if learned(losses, getattr(t, "stop_loss", 0.0)):
                        log(f"  loss under {t.stop_loss} for 3 steps: stopping at step "
                            f"{state.global_step}/{state.max_steps}")
                        control.should_training_stop = True
                return control

        log(f"LoRA: {len(rows)} examples, {steps} steps, lr {t.learning_rate}, "
            f"batch {micro}x{accum}{' packed' if packed else ''}, loss on {t.loss_on}, targets "
            f"{getattr(t, 'lora_target_regex', '') or ','.join(t.lora_targets)}")
        t0 = time.time()
        (Packed if packed else Trainer)(model=model, args=TrainingArguments(**kw), train_dataset=ds,
                data_collator=collate, callbacks=[Beat()]).train()
        os.makedirs(out_dir, exist_ok=True)
        model.save_pretrained(out_dir)
        if t.strength != 1.0:
            scale_adapter(out_dir, t.strength)
        log(f"LoRA: done ({time.time() - t0:.0f}s) -> {out_dir}")
        if lend:
            try:
                _give_back(self.cfg, model, tok, mark, use_cache)
            except Exception as e:           # never lose a finished training to the clean-up
                log(f"LoRA: could not reuse the base model ({type(e).__name__}: {e}): reloading")
                _LIVE.update(key=None, model=None, tok=None)
        del model
        import gc
        gc.collect()
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return out_dir

    def generator_with(self, adapter: Optional[str]) -> HFGenerator:
        return HFGenerator(cfg=self.cfg, adapter_path=adapter)
