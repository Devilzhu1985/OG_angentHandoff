import json, unreal
def run(result_file=None, seq="", **_):
    s=unreal.EditorAssetLibrary.load_asset(seq); out={"ok":True,"lines":[],"rows":{}}
    for b in s.get_bindings():
        n=str(b.get_display_name())
        if n not in ("BP_Whole_001_test","BP_Cutscene_Character_70005"): continue
        for t in b.get_tracks():
            if t.get_class().get_name()!="MovieSceneSpawnTrack": continue
            for sec in t.get_sections():
                d={}
                try:
                    ch=sec.get_all_channels()
                    for c in ch:
                        keys=c.get_keys()
                        d["default"]=c.get_default() if hasattr(c,'get_default') else None
                        d["keys"]=[(k.get_time().frame_number.value, k.get_value()) for k in keys][:10]
                except Exception as e: d["err"]=str(e)
                try: d["has_start"]=sec.has_start_frame(); d["has_end"]=sec.has_end_frame()
                except Exception: pass
                out["rows"][n]=d
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
