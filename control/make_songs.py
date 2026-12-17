"""Makes songs with ACE-Step on this PC's graphics card. The TPN Control Center runs it inside the ACE-Step folder:
   python make_songs.py songs.json <where the songs go>
Lines that start with TPN: are read by the control center."""
import glob, json, os, re, sys, time

HERE = os.getcwd()
sys.path.insert(0, HERE)


def tell(**k): print("TPN:" + json.dumps(k), flush=True)


def main():
    todo, out = json.load(open(sys.argv[1], encoding="utf-8")), sys.argv[2]
    os.makedirs(out, exist_ok=True)
    left = [s for s in todo if not os.path.exists(os.path.join(out, s["id"] + ".mp3"))]
    if not left:
        return tell(done=True)
    tell(step="Loading the music maker. The first time, it downloads about 10 GB")
    import soundfile as sf, torch
    if not torch.cuda.is_available():
        return tell(failed="The music maker can't see the graphics card.")
    from acestep.handler import AceStepHandler
    from acestep.inference import GenerationConfig, GenerationParams, generate_music
    from acestep.llm_inference import LLMHandler
    dit = AceStepHandler()
    why, ok = dit.initialize_service(project_root=HERE, config_path="acestep-v15-turbo", device="cuda", offload_to_cpu=True, prefer_source="huggingface")
    if not ok:
        return tell(failed="The music model didn't load: " + str(why)[:300])
    # the planner writes the arrangement. If it can't load, songs still get made, just less carefully
    llm = LLMHandler()
    why, planner = llm.initialize(checkpoint_dir=os.path.join(HERE, "checkpoints"), lm_model_path="acestep-5Hz-lm-1.7B", backend="pt", device="cuda", offload_to_cpu=True)
    if not planner:
        print("planner:", why, flush=True)
    tmp = os.path.join(out, "making"); made = 0
    for n, s in enumerate(left, 1):
        tell(step=f"Making {s['title']} ({n} of {len(left)})")
        t = time.time()
        words = s.get("lyrics", "")
        p = GenerationParams(task_type="text2music", caption=s["style"], lyrics=words or "[Instrumental]", instrumental=not words, vocal_language="en" if words else "unknown",
                             bpm=s.get("bpm"), keyscale=s.get("key", ""), timesignature=s.get("time", "4"), duration=float(s["seconds"]),
                             inference_steps=8, guidance_scale=1.0, shift=3.0, seed=-1, thinking=bool(planner), fade_out_duration=2.0)
        try:
            r = generate_music(dit, llm if planner else None, params=p, config=GenerationConfig(batch_size=1, audio_format="wav"), save_dir=tmp)
            path = next((a.get("path") for a in r.audios if a.get("path")), None) if r.success else None
            if not path:
                raise RuntimeError(r.error or r.status_message or "no sound came back")
            data, rate = sf.read(path, dtype="float32")
            if not len(data) or abs(data).max() < 0.01:
                raise RuntimeError("it came out silent")
            final = os.path.join(out, s["id"] + ".mp3")
            sf.write(final + ".part", data, rate, format="MP3"); os.replace(final + ".part", final)
            info = {k: s[k] for k in ("id", "title", "artist", "kind")} | {"seconds": round(len(data) / rate), "took": round(time.time() - t)}
            with open(os.path.join(out, s["id"] + ".json"), "w", encoding="utf-8") as f:
                json.dump(info, f)
            made += 1; tell(song=info)
        except Exception as e:
            torch.cuda.empty_cache(); print("song failed:", repr(e), flush=True); tell(skipped=s["title"], why=str(e)[:200])
        for f in glob.glob(os.path.join(tmp, "*")):
            try: os.remove(f)
            except OSError: pass
    tell(done=True) if made else tell(failed="None of the songs worked.")


if __name__ == "__main__":
    main()
