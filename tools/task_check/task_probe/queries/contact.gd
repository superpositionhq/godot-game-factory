extends "../query.gd"
## contact (Lab game grader 1.53.0): what the bodies `a` selects do where they meet `b` (the bodies another select
## matches, or {"static": true}: every static collision), read every frame of the play's clock for each `a` body (the
## first 16 its select matches at that frame). Each sample lists the frames since the one before.
## rows: {"name", "frames": [[t, depth, size, gap, tunnel, step], ...]} in metres (contacts.py): depth, how far its shapes are
## sunk into a b shape; size, its smallest extent; gap, how far its shapes are from the nearest b shape along the line
## between their centres (null with b static); tunnel, 1 when the path of a shape's centre from where it was at the last
## frame it touched no b shape (the frame before, or before a touch of at most TOUCHED frames) to where it is crosses a b
## shape, touching none now: it passed through b between frames (a turn never reads as one); step, how far it moved since the frame before. Its shapes are its collision shapes as the game made them,
## read even when disabled; a body with none is read by each drawn part's own box, turned with it.

const MAX_BODIES := 16  # checks.CONTACT_BODIES
const MAX_TARGETS := 16  # the b bodies of a select read at once, at most
const MARGIN := 0.01  # m: what is this near a body's shapes touches it
const ALL_LAYERS := 0xFFFFFFFF
const HITS := 32  # what one shape query returns, at most
const SKIPS := 4  # bodies that are not b a cast passes before it gives up on reaching one
const TOUCHED := 2  # frames a body may touch b on its way through and still be read as passing through (tunnel)

var _a: Dictionary = {}
var _b: Dictionary = {}
var _static := false
# instance id -> {name, frames, size, last: its shapes' transforms at the last frame it touched no b (or null), run: the
# frames it has touched b since, at: where it was the frame before (or null)}
var _bodies: Dictionary = {}
var _order: Array = []  # instance ids, in the order first read


func load_query() -> void:
	_a = Find.obj(def, "a")
	Find.check(_a, "%s %s" % [kind, id])
	var b := Find.obj(def, "b")
	_static = Find.flag(b, "static")
	if not _static:
		_b = b
		Find.check(_b, "%s %s" % [kind, id])


func frame(_dt: float) -> void:
	if not probe._counted:
		return  # a frame of a wait or a scene change: the play's clock stands still
	var t: float = probe.elapsed()
	var targets: Array = []
	if not _static:
		for n in Find.objects(_b):
			if n is Node3D and targets.size() < MAX_TARGETS:
				targets.append(n)
	var read := 0
	for n in Find.objects(_a):
		if read >= MAX_BODIES:
			break
		if not n is Node3D or not n.is_inside_tree() or targets.has(n):
			continue
		var shapes := _shapes(n as Node3D)
		if shapes.is_empty():
			continue
		read += 1
		var key: int = n.get_instance_id()
		if not _bodies.has(key):
			_bodies[key] = {"name": "%s#%s" % [n.name, key], "frames": [], "size": _size(shapes), "last": null,
				"run": 0, "at": null}
			_order.append(key)
		var body: Dictionary = _bodies[key]
		var space := (n as Node3D).get_world_3d().direct_space_state if (n as Node3D).get_world_3d() != null else null
		if space == null:
			continue
		var own := _rids(n)
		var depth := 0.0
		var touching := false
		for s: Array in shapes:
			var hit := _depth(space, s, own, targets)
			touching = touching or hit >= 0.0
			depth = maxf(depth, hit)
		var gap: Variant = null
		if not _static:
			gap = 0.0 if touching else _gap(space, shapes, own, targets)
		var tunnel := 0
		var last: Variant = body["last"]
		if touching:
			body["run"] += 1
			if body["run"] > TOUCHED:
				body["last"] = null
		else:
			if last != null and (last as Array).size() == shapes.size():
				for i in shapes.size():
					if _crosses(space, shapes[i][0], last[i], shapes[i][1], own, targets):
						tunnel = 1
						break
			body["last"] = shapes.map(func(s: Array) -> Transform3D: return s[1])
			body["run"] = 0
		var at := (n as Node3D).global_position
		var step: float = 0.0 if body["at"] == null else at.distance_to(body["at"])
		body["at"] = at
		body["frames"].append([t, depth, body["size"], gap, tunnel, step])


func _shapes(n: Node3D) -> Array:
	## [[Shape3D, its global transform]] of a body's collision shapes, disabled ones too (its own, else those of the
	## collision objects under it); none: each drawn part's bounds as a box turned with it
	var found: Array = []
	var bodies: Array = [n] if n is CollisionObject3D else n.find_children("*", "CollisionObject3D", true, false)
	for body: CollisionObject3D in bodies.slice(0, 8):
		for owner_id in body.get_shape_owners():
			var at := body.global_transform * body.shape_owner_get_transform(owner_id)
			for k in body.shape_owner_get_shape_count(owner_id):
				var shape := body.shape_owner_get_shape(owner_id, k)
				if shape != null:
					found.append([shape, at])
	if not found.is_empty():
		return found
	# none: each drawn part by its own box, turned with it (a body the game makes solid by its own code)
	var drawn: Array = [n] if n is GeometryInstance3D else []
	drawn.append_array(n.find_children("*", "GeometryInstance3D", true, false))
	for v: GeometryInstance3D in drawn:
		var local := v.get_aabb()
		if found.size() >= 8 or not v.is_visible_in_tree() or local.size == Vector3.ZERO:
			continue
		var xf := v.global_transform
		var shape := BoxShape3D.new()
		shape.size = local.size * xf.basis.get_scale().abs()
		found.append([shape, Transform3D(xf.basis.orthonormalized(), xf * local.get_center())])
	return found


func _size(shapes: Array) -> float:
	## the smallest extent of a body's shapes, together
	var bounds: Variant = null
	for s: Array in shapes:
		var mesh: Mesh = (s[0] as Shape3D).get_debug_mesh()
		if mesh == null:
			continue
		var box: AABB = (s[1] as Transform3D) * mesh.get_aabb()
		bounds = box if bounds == null else (bounds as AABB).merge(box)
	if bounds == null:
		return 0.0
	var size := (bounds as AABB).size
	return minf(size.x, minf(size.y, size.z))


func _rids(n: Node) -> Array[RID]:
	## the body's own collision objects, which its queries leave out
	var out: Array[RID] = []
	if n is CollisionObject3D:
		out.append((n as CollisionObject3D).get_rid())
	for c in n.find_children("*", "CollisionObject3D", true, false):
		out.append((c as CollisionObject3D).get_rid())
	return out


func _is_b(collider: Object, targets: Array) -> bool:
	## whether a collider the space returned is b: one of the b bodies (or under one), or static collision
	if collider == null or not collider is Node:
		return false
	if _static:
		if collider is RigidBody3D:
			return (collider as RigidBody3D).freeze
		return not collider is CharacterBody3D and not collider is Area3D and not collider is PhysicalBone3D
	var node := collider as Node
	for _i in 8:
		if node == null:
			return false
		if targets.has(node):
			return true
		node = node.get_parent()
	return false


func _params(shape: Shape3D, at: Transform3D, exclude: Array[RID], margin: float) -> PhysicsShapeQueryParameters3D:
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = shape
	q.transform = at
	q.margin = margin
	q.exclude = exclude
	q.collision_mask = ALL_LAYERS
	return q


func _depth(space: PhysicsDirectSpaceState3D, s: Array, own: Array[RID], targets: Array) -> float:
	## how far one shape is sunk into a b shape (0 touching); -1 when it touches none
	var near := space.intersect_shape(_params(s[0], s[1], own, MARGIN), HITS)
	var others: Array[RID] = own.duplicate()
	var touching := false
	for hit: Dictionary in near:
		if _is_b(hit.get("collider"), targets):
			touching = true
		else:
			others.append(hit.get("rid"))
	if not touching:
		return -1.0
	var deepest := 0.0
	var points := space.collide_shape(_params(s[0], s[1], others, 0.0), HITS)
	for i in range(0, points.size() - 1, 2):
		deepest = maxf(deepest, (points[i] as Vector3).distance_to(points[i + 1]))
	return deepest


func _cast(space: PhysicsDirectSpaceState3D, shape: Shape3D, from: Transform3D, motion: Vector3, own: Array[RID],
		targets: Array) -> float:
	## the share (0-1) of `motion` the shape moves from `from` before it touches a b shape, bodies that are not b passed
	## through; 1 when it reaches none
	var exclude: Array[RID] = own.duplicate()
	for _i in SKIPS:
		var q := _params(shape, from, exclude, 0.0)
		q.motion = motion
		var safe := space.cast_motion(q)
		if safe.is_empty() or safe[1] >= 1.0:
			return 1.0
		var there := _params(shape, from.translated(motion * safe[1]), exclude, 0.0)
		var info := space.get_rest_info(there)
		if info.is_empty():
			return 1.0
		var collider := instance_from_id(info.get("collider_id", 0))
		if _is_b(collider, targets):
			return safe[0]
		exclude.append(info.get("rid"))
	return 1.0


func _gap(space: PhysicsDirectSpaceState3D, shapes: Array, own: Array[RID], targets: Array) -> Variant:
	## the nearest b body's distance: each shape moved along the line from its centre to the b body's, till it touches
	## it (the whole line when it never does); null with no b body
	var best: Variant = null
	for target: Node3D in targets:
		if not target.is_inside_tree():
			continue
		for s: Array in shapes:
			var line: Vector3 = target.global_position - (s[1] as Transform3D).origin
			var share := _cast(space, s[0], s[1], line, own, targets)
			var d := line.length() * share
			best = d if best == null else minf(best, d)
	return best


func _crosses(space: PhysicsDirectSpaceState3D, _shape: Shape3D, before: Transform3D, now: Transform3D,
		own: Array[RID], targets: Array) -> bool:
	## whether the path of the shape's centre from where it was to where it is crosses a b shape (its turn on the way left
	## out: a body tumbling beside a surface never moves its centre across it), bodies that are not b passed through
	if now.origin.distance_to(before.origin) < MARGIN:
		return false
	var exclude: Array[RID] = own.duplicate()
	for _i in SKIPS:
		var q := PhysicsRayQueryParameters3D.create(before.origin, now.origin, ALL_LAYERS, exclude)
		var hit := space.intersect_ray(q)
		if hit.is_empty():
			return false
		if _is_b(hit.get("collider"), targets):
			return true
		exclude.append(hit.get("rid"))
	return false


func sample(_t: float, sample: Dictionary) -> void:
	var rows: Array = []
	for key in _order:
		var body: Dictionary = _bodies[key]
		if body["frames"].is_empty():
			continue
		rows.append({"name": body["name"], "frames": body["frames"]})
		body["frames"] = []
	sample["rows"] = rows
