import json, math, os, unreal
def run(result_file=None, label="", out_dir="", bias=-2.0, **_):
    w=unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem).get_editor_world(); out={"ok":False,"lines":[]}
    a=[x for x in unreal.GameplayStatics.get_all_actors_of_class(w,unreal.Actor) if x.get_actor_label()==label][0]
    m=a.get_component_by_class(unreal.SkeletalMeshComponent)
    o=m.get_world_location(); r=110.0; o=unreal.Vector(o.x,o.y,o.z+90)
    out["mesh_loc"]=[round(v) for v in o.to_tuple()]
    eas=unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    rt=unreal.RenderingLibrary.create_render_target2d(w,768,768,unreal.TextureRenderTargetFormat.RTF_RGBA8)
    cap=eas.spawn_actor_from_class(unreal.SceneCapture2D,unreal.Vector(0,0,0),unreal.Rotator(0,0,0))
    c=cap.capture_component2d; c.set_editor_property("texture_target",rt); c.set_editor_property("capture_source",unreal.SceneCaptureSource.SCS_FINAL_COLOR_LDR)
    c.set_editor_property("fov_angle",40.0)
    try: c.set_editor_property("render_in_main_renderer",True)
    except Exception: pass
    pp=c.get_editor_property("post_process_settings")
    for k,v in (("override_auto_exposure_method",True),("auto_exposure_method",unreal.AutoExposureMethod.AEM_MANUAL),("override_auto_exposure_bias",True),("auto_exposure_bias",float(bias)),("override_auto_exposure_apply_physical_camera_exposure",True),("auto_exposure_apply_physical_camera_exposure",False)):
        try: pp.set_editor_property(k,v)
        except Exception: pass
    c.set_editor_property("post_process_settings",pp)
    os.makedirs(out_dir,exist_ok=True); shots=[]
    try:
        for i,(mode,yaw) in enumerate((("scene",30),("only",30),("only",210))):
            d=r/math.tan(math.radians(20))*1.2; p=math.radians(-10); y=math.radians(yaw)
            cap.set_actor_location_and_rotation(unreal.Vector(o.x-math.cos(p)*math.cos(y)*d,o.y-math.cos(p)*math.sin(y)*d,o.z-math.sin(p)*d),unreal.Rotator(0,-10,yaw),False,False)
            c.clear_show_only_components()
            c.set_editor_property("primitive_render_mode", unreal.SceneCapturePrimitiveRenderMode.PRM_USE_SHOW_ONLY_LIST if mode=="only" else unreal.SceneCapturePrimitiveRenderMode.PRM_RENDER_SCENE_PRIMITIVES)
            if mode=="only": c.show_only_actor_components(a)
            c.capture_scene(); c.capture_scene()
            f="%s_%d_%s.png"%(label,i,mode); unreal.RenderingLibrary.export_render_target(w,rt,out_dir,f); shots.append(f)
        out["ok"]=True
    finally: eas.destroy_actor(cap)
    out["shots"]=shots; json.dump(out,open(result_file,"w"),indent=1,default=str); return out
