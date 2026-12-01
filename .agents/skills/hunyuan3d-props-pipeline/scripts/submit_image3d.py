import sys, io, os, base64, json, importlib.util
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
SCRIPT = r"C:/Users/hongczhu/AppData/Local/Programs/WorkBuddy/resources/app.asar.unpacked/resources/plugins/workbuddy-builtin/skills/buddy-multimodal-generation/scripts/buddy-cloud.py"
spec = importlib.util.spec_from_file_location("bc", SCRIPT)
bc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bc)

img_path, prompt, token, out_json = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]
os.makedirs(os.path.dirname(out_json), exist_ok=True)
with open(img_path, "rb") as f:
    data = f.read()
print(f"[INFO] image {img_path} {len(data)//1024}KB", file=sys.stderr)
b64 = base64.b64encode(data).decode("ascii")
print(f"[INFO] base64 {len(b64)} chars", file=sys.stderr)

body = bc._build_3d_body(prompt=prompt, image_base64=b64, enable_pbr=True, model="3.1")
cfg = bc._PROVIDER_MAP["3d"]
endpoint = bc._resolve_default_endpoint()
print(f"[INFO] endpoint={endpoint}", file=sys.stderr)

def save(obj):
    with open(out_json, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    print(f"[INFO] saved -> {out_json}", file=sys.stderr)

submit = bc._call_api(endpoint, cfg["provider"], cfg["service"], cfg["version"], cfg["submit_action"], body, token)
job_id = submit.get("JobId")
if not job_id:
    save({"error": "NO_JOB_ID", "raw": submit})
    sys.exit(0)
print(f"[INFO] job_id={job_id}", file=sys.stderr)

result = bc._poll_job(endpoint, cfg["provider"], cfg["service"], cfg["version"], cfg["query_action"], job_id, token, 5, 600)
out = bc._format_output(result, job_id=job_id)
save(out)
print(json.dumps(out, ensure_ascii=False))
