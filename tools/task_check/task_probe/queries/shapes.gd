extends "../query.gd"
## shapes: the collision shapes of what `select` matches (Lab game grader 1.52.0; contract section 3, "shapes"), for
## the checker's clearance and overlap (game_grader/scene.py): each matched node (one under another matched node is
## part of it) with its physics bodies' shapes, each a box, a segment or a point swept by a radius.
## "value": {"objects": [{"id", "shapes": [{c, x, y, z, r}]}]}; {"capped": true} past 64 objects with shapes.

const Kit := preload("../scene_kit.gd")

var _select: Dictionary = {}


func load_query() -> void:
	_select = Find.obj(def, "select")
	if _select.is_empty():
		probe.error("shapes %s: no select" % id)


func sample(_t: float, sample: Dictionary) -> void:
	sample["value"] = null
	if _select.is_empty():
		return
	var nodes := Find.objects(_select)
	var objects: Array = []
	for n in nodes:
		var under := false
		for other in nodes:
			if other != n and other.is_ancestor_of(n):
				under = true
				break
		if under:
			continue
		var found := Kit.shapes(n)
		if found.is_empty():
			continue
		objects.append({"id": str(n.get_instance_id()), "shapes": found})
		if objects.size() > Kit.CAP:
			sample["value"] = {"capped": true}
			return
	sample["value"] = {"objects": objects}
