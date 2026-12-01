import json, unreal
def walk(seq, depth, out):
    d={"seq":seq.get_path_name().split('.')[-1],"tracks":[],"bindings":[]}
    for t in seq.get_tracks():
        secs=[]
        for s in t.get_sections():
            e={"cls":s.get_class().get_name()}
            try: e["range"]=[s.get_start_frame(),s.get_end_frame()]
            except Exception: pass
            if hasattr(s,"get_sequence") and s.get_sequence() and depth<3:
                e["sub"]=walk(s.get_sequence(),depth+1,out)
            secs.append(e)
        d["tracks"].append({"cls":t.get_class().get_name(),"n":len(secs),"secs":secs[:12]})
    for b in seq.get_bindings():
        cls=[]
        try: cls=[x.get_class().get_name() for x in b.get_tracks()]
        except Exception: pass
        d["bindings"].append([str(b.get_display_name()),cls[:6]])
    return d
def run(result_file=None, sequence="", **_):
    seq=unreal.EditorAssetLibrary.load_asset(sequence)
    out={"ok":True,"lines":[]}
    out["tree"]=walk(seq,0,out)
    out["legacy"]={k:hasattr(unreal,k) for k in ("AutomatedLevelSequenceCapture","SequencerTools","MovieSceneCaptureSettings","ImageSequenceProtocol_PNG","VideoCaptureProtocol","CompositionGraphCaptureProtocol")}
    if hasattr(unreal,"SequencerTools"): out["st"]=[m for m in dir(unreal.SequencerTools) if 'render' in m.lower() or 'capture' in m.lower()]
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world()
    lsa=[(a.get_actor_label(), a.get_sequence().get_path_name() if a.get_sequence() else None) for a in unreal.GameplayStatics.get_all_actors_of_class(w, unreal.LevelSequenceActor)]
    out["lsa"]=lsa[:30]
    out["cams"]=len(unreal.GameplayStatics.get_all_actors_of_class(w, unreal.CineCameraActor))
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
