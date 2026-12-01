import json, unreal
KEYS=("output_directory","output_resolution","output_frame_rate","file_name_format","temporal_sample_count","spatial_sample_count","num_warm_up_frames","layer_name","shutter_timing","override_output_directory","override_output_resolution","override_output_frame_rate","override_file_name_format","override_temporal_sample_count","override_num_warm_up_frames","override_layer_name","override_scalability_quality_level","scalability_quality_level")
def desc(n):
    d={"cls":n.get_class().get_name()}
    for k in KEYS:
        try: v=n.get_editor_property(k); d[k]=v.get_path_name() if hasattr(v,'get_path_name') else str(v)
        except Exception: pass
    return d
def run(result_file=None, graph="", **_):
    g=unreal.EditorAssetLibrary.load_asset(graph)
    out={"ok":True,"lines":[],"branches":{}}
    out["sig"]=str(getattr(g.get_nodes_for_branch,'__doc__',''))[:600]
    out["out_pins"]=[]
    try:
        o=g.get_output_node()
        for p in o.get_editor_property("input_pins"):
            out["out_pins"].append(str(p.get_editor_property("properties").get_editor_property("label")))
    except Exception as e: out["pins_err"]=str(e)
    try: names=[str(x) for x in g.get_branch_names()]
    except Exception as e: names=["Globals","Layer1","Default"]; out["bn_err"]=str(e)
    out["branch_names"]=names
    for b in names:
        try:
            ns=g.get_nodes_for_branch(unreal.MovieGraphNode, b)
            out["branches"][b]=[desc(n) for n in ns]
        except Exception as e:
            out["branches"][b]="err %s"%e
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
