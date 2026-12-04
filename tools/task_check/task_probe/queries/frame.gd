extends "../query.gd"
## frame: how the game's camera frames what `select` matches (Lab game grader 1.52.0; contract section 3, "frame"):
## its drawn boxes, the camera as the checker projects with it, and how many of the boxes' lattice points in view a
## ray from the camera finds hidden by a body that isn't one of the selected nodes' or the player's (areas never).
## The checker works on_screen, area, offset, third and occluded out of it (game_grader/scene.py).
## "value": {"camera": {at, forward, right, up, tan | ortho}, "boxes": [{c, x, y, z}], "points", "blocked"};
## {"capped": true} past 64 boxes; null without a 3D camera or with nothing selected that draws.

const Kit := preload("../scene_kit.gd")

var _select: Dictionary = {}


func load_query() -> void:
	_select = Find.obj(def, "select")
	if _select.is_empty():
		probe.error("frame %s: no select" % id)


func sample(_t: float, sample: Dictionary) -> void:
	sample["value"] = null
	var view: Node = probe.view()
	if _select.is_empty() or not (view is Camera3D):
		return
	var cam := view as Camera3D
	var nodes := Find.objects(_select)
	var boxes: Variant = Kit.boxes(nodes)
	if boxes == null:
		sample["value"] = {"capped": true}
		return
	if (boxes as Array).is_empty():
		return
	var state := Kit.space(probe)
	var skip := Kit.owned_rids(nodes + [probe.player()])
	var seen: Array[Vector3] = []
	for p in Kit.lattice(boxes):
		if Kit.in_view(cam, p):
			seen.append(p)
	var aimed := Kit.thinned(seen)
	var hidden := 0
	if state != null:
		for p in aimed:
			if Kit.blocked(state, cam.global_position, p, skip):
				hidden += 1
	else:
		probe.error("frame %s: the physics space can't be read from the game's thread: occluded has no value" % id)
	sample["value"] = {"camera": Kit.camera(cam), "boxes": boxes, "points": float(aimed.size()) if state != null else 0.0,
		"blocked": float(hidden)}
