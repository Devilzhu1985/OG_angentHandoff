import json, unreal
def run(result_file=None, seq="", **_):
    s=unreal.EditorAssetLibrary.load_asset(seq); out={"ok":True,"lines":[],"rows":[]}
    for b in s.get_bindings():
        p=b.get_parent()
        try: pn=str(p.get_display_name()) if p and p.get_id()!=unreal.Guid() else None
        except Exception: pn=None
        row={"name":str(b.get_display_name()),"parent":pn,"cls":str(b.get_possessed_object_class().get_name()) if b.get_possessed_object_class() else None}
        if row["name"] in ("ChaosCloth","CharacterMesh0","Groom","BP_Cutscene_Character_70005","BP_Whole_001_test","SK_Whole_001_Body"):
            row["tracks"]=[]
            for t in b.get_tracks():
                td={"cls":t.get_class().get_name()}
                try: td["prop"]=str(t.get_property_name())
                except Exception: pass
                td["n"]=len(t.get_sections())
                row["tracks"].append(td)
        out["rows"].append(row)
    json.dump(out,open(result_file,"w"),indent=1,default=str); return out
