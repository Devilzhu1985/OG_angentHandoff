import json, unreal
def run(result_file=None, graph="", **_):
    g=unreal.EditorAssetLibrary.load_asset(graph)
    out={"ok":True,"lines":[],"methods":[m for m in dir(g) if not m.startswith('_')]}
    nodes=[]
    for fn in ("get_nodes","get_all_nodes"):
        if hasattr(g,fn):
            try: nodes=list(getattr(g,fn)()); out["via"]=fn; break
            except Exception as e: out[fn+"_err"]=str(e)
    if not nodes:
        try: nodes=[g.get_input_node(), g.get_output_node()]; out["via"]="io"
        except Exception as e: out["io_err"]=str(e)
    rows=[]
    for n in nodes:
        if not n: continue
        d={"cls":n.get_class().get_name()}
        props=[p for p in dir(n) if not p.startswith('_')]
        for k in ("output_directory","output_resolution","output_frame_rate","file_name_format","temporal_sample_count","spatial_sample_count","num_warm_up_frames","layer_name","shutter_timing","override_output_directory","override_output_resolution","override_output_frame_rate","override_file_name_format","override_temporal_sample_count"):
            try: v=n.get_editor_property(k); d[k]=v.get_path_name() if hasattr(v,'get_path_name') else str(v)
            except Exception: pass
        rows.append(d)
    out["nodes"]=rows
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
