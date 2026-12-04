extends "../query.gd"
## track (Lab game grader 1.52.0): the objects a select matches (the first 16, found at the first frame of the play's
## clock that any matches), followed every frame of the clock: where each is, its velocity, how many bodies its
## collision shapes touch and whether the play is acting on the game. Each sample lists the frames since the one before.
## rows: {"name", "frames": [[t, x, y, z, vx, vy, vz, contacts, input], ...]}; "gravity": the project's (m/s^2)
## A query with "support" (Lab game grader 1.54.0, WP7: unsupported_at_rest) adds [held, pinned, support, sink] to each
## frame (_rest), read only while the object moves slower than REST_SPEED (null otherwise).

const MAX_BODIES := 16  # checks.TRACK_BODIES
const MARGIN := 0.01  # m: what is this near a body's shape touches it
const REACH := 0.01  # m: a point of a body's underside this near a collider below it rests on it (tracks.REACH)
const REST_SPEED := 0.1  # m/s: support is read below this speed (tracks.REST_SPEED, 0.02, with room)
const ALL_LAYERS := 0xFFFFFFFF
const HITS := 32  # contact points one shape query returns, at most

var _select: Dictionary = {}
var _found := false
var _bodies: Array = []  # [weakref, name, last place or null]
var _frames: Array = []  # each body's frames since the previous sample
var _support := false  # (1.54.0) its frames carry each body's support
var _joints: Variant = null  # (1.54.0) the scene's joints (null: to be found again, at the first read after a sample)


func load_query() -> void:
	_select = Find.obj(def, "select")
	Find.check(_select, "%s %s" % [kind, id])
	_support = Find.flag(def, "support")


func frame(dt: float) -> void:
	if not probe._counted:
		return  # a frame of a wait or a scene change: the play's clock stands still
	if not _found:
		for n in Find.objects(_select).slice(0, MAX_BODIES):
			if n is Node3D:
				_bodies.append([weakref(n), "%s#%s" % [n.name, n.get_instance_id()], null])
				_frames.append([])
		_found = not _bodies.is_empty()
	var t: float = probe.elapsed()
	var acting: bool = probe._inputs.acting(t)
	for i in _bodies.size():
		var n: Node3D = _bodies[i][0].get_ref()
		if n == null or not n.is_inside_tree():
			continue
		var at := n.global_position
		var moved: float = INF if _bodies[i][2] == null or dt <= 0.0 else at.distance_to(_bodies[i][2]) / dt
		var v: Variant = null
		if n is RigidBody3D:
			v = (n as RigidBody3D).linear_velocity
		elif n is CharacterBody3D:
			v = (n as CharacterBody3D).velocity
		elif _bodies[i][2] != null and dt > 0.0:
			v = (at - (_bodies[i][2] as Vector3)) / dt
		else:
			v = Vector3.ZERO
		_bodies[i][2] = at
		var velocity := v as Vector3
		var angular := (n as RigidBody3D).angular_velocity if n is RigidBody3D else Vector3.ZERO
		var mass: Variant = (n as RigidBody3D).mass if n is RigidBody3D else null
		var row := [t, at.x, at.y, at.z, velocity.x, velocity.y, velocity.z, _contacts(n), 1 if acting else 0,
			angular.x, angular.y, angular.z, mass]
		if _support:
			row.append_array(_rest(n, minf(velocity.length(), moved)))
		_frames[i].append(row)


func _contacts(n: Node3D) -> int:
	## the other bodies within MARGIN of a body's collision shapes, each once
	if not n is CollisionObject3D:
		return 0
	var body := n as CollisionObject3D
	var space := body.get_world_3d().direct_space_state if body.get_world_3d() != null else null
	if space == null:
		return 0
	var seen := {}
	for owner_id in body.get_shape_owners():
		if body.is_shape_owner_disabled(owner_id):
			continue
		var at := body.global_transform * body.shape_owner_get_transform(owner_id)
		for k in body.shape_owner_get_shape_count(owner_id):
			var query := PhysicsShapeQueryParameters3D.new()
			query.shape = body.shape_owner_get_shape(owner_id, k)
			query.transform = at
			query.margin = MARGIN
			query.exclude = [body.get_rid()]
			query.collision_mask = body.collision_mask
			for hit: Dictionary in space.intersect_shape(query, 32):
				seen[hit.get("collider_id", 0)] = true
	return seen.size()


func _rest(n: Node3D, speed: float) -> Array:
	## [held, pinned, support, sink] (1.54.0): held 1 when physics does not move it down (not a RigidBody3D, frozen, its
	## gravity off, its fall locked, its own integrator); pinned 1 when a joint ties it to nothing or to something held;
	## support, how far (m) its centre of mass lies outside the hull of its support points, -1 with none: the points
	## where its collision shapes, moved REACH down, meet a collider its mask collides with, below its centre of mass;
	## sink, how deep (m) its shapes sit in any other collider. Nulls while it moves faster than REST_SPEED (`speed`: the
	## smaller of its velocity and how far it moved since the frame before, as a frozen body keeps its velocity).
	if speed >= REST_SPEED:
		return [null, null, null, null]
	var space := n.get_world_3d().direct_space_state if n.get_world_3d() != null else null
	if space == null:
		return [null, null, null, null]
	if _joints == null:
		_joints = n.get_tree().root.find_children("*", "Joint3D", true, false)
	var held := 1 if _held(n) else 0
	var pinned := 1 if _pinned(n) else 0
	var shapes := _shapes(n)
	if shapes.is_empty():
		return [held, pinned, -1.0, 0.0]
	var own := _rids(n)
	var mask: int = (n as CollisionObject3D).collision_mask if n is CollisionObject3D else ALL_LAYERS
	var com := n.global_position
	if n is RigidBody3D:
		var state := PhysicsServer3D.body_get_direct_state((n as RigidBody3D).get_rid())
		if state != null:
			com += state.center_of_mass
	var points := PackedVector2Array()
	var sink := 0.0
	for s: Array in shapes:
		var at: Transform3D = s[1]
		var below := space.collide_shape(_params(s[0], at.translated(Vector3.DOWN * REACH), own, mask), HITS)
		for k in range(0, below.size() - 1, 2):
			var p: Vector3 = ((below[k] as Vector3) + (below[k + 1] as Vector3)) * 0.5
			if p.y <= com.y:
				points.append(Vector2(p.x, p.z))
		var into := space.collide_shape(_params(s[0], at, own, ALL_LAYERS), HITS)
		for k in range(0, into.size() - 1, 2):
			sink = maxf(sink, (into[k] as Vector3).distance_to(into[k + 1]))
	var support := -1.0 if points.is_empty() else _outside(Vector2(com.x, com.z), points)
	return [held, pinned, support, sink]


func _held(n: Node3D) -> bool:
	if not n is RigidBody3D:
		return true
	var b := n as RigidBody3D
	return b.freeze or b.gravity_scale <= 0.0 or b.axis_lock_linear_y or b.custom_integrator


func _pinned(n: Node3D) -> bool:
	for found: Variant in (_joints as Array):
		if not is_instance_valid(found) or not (found as Joint3D).is_inside_tree():
			continue
		var j := found as Joint3D
		var a := j.get_node_or_null(j.node_a)
		var b := j.get_node_or_null(j.node_b)
		if a != n and b != n:
			continue
		var other: Node = b if a == n else a
		if other == null or not other is Node3D or _held(other as Node3D):
			return true
	return false


func _shapes(n: Node3D) -> Array:
	## [[Shape3D, its global transform]] of a body's enabled collision shapes (its own, else those of the collision
	## objects under it)
	var found: Array = []
	var bodies: Array = [n] if n is CollisionObject3D else n.find_children("*", "CollisionObject3D", true, false)
	for body: CollisionObject3D in bodies.slice(0, 8):
		for owner_id in body.get_shape_owners():
			if body.is_shape_owner_disabled(owner_id):
				continue
			var at := body.global_transform * body.shape_owner_get_transform(owner_id)
			for k in body.shape_owner_get_shape_count(owner_id):
				var shape := body.shape_owner_get_shape(owner_id, k)
				if shape != null:
					found.append([shape, at])
	return found


func _rids(n: Node) -> Array[RID]:
	var out: Array[RID] = []
	if n is CollisionObject3D:
		out.append((n as CollisionObject3D).get_rid())
	for c in n.find_children("*", "CollisionObject3D", true, false):
		out.append((c as CollisionObject3D).get_rid())
	return out


func _params(shape: Shape3D, at: Transform3D, exclude: Array[RID], mask: int) -> PhysicsShapeQueryParameters3D:
	var q := PhysicsShapeQueryParameters3D.new()
	q.shape = shape
	q.transform = at
	q.margin = 0.0
	q.exclude = exclude
	q.collision_mask = mask
	return q


static func _outside(c: Vector2, points: PackedVector2Array) -> float:
	## how far c lies outside the convex hull of points (0 inside or on it)
	var hull := Geometry2D.convex_hull(points)  # closed: its first point again last
	if hull.size() <= 2:
		return c.distance_to(points[0])
	if hull.size() == 3:  # two points: a segment
		return c.distance_to(Geometry2D.get_closest_point_to_segment(c, hull[0], hull[1]))
	var poly := hull.slice(0, hull.size() - 1)
	if Geometry2D.is_point_in_polygon(c, poly):
		return 0.0
	var best := INF
	for k in poly.size():
		var e := Geometry2D.get_closest_point_to_segment(c, poly[k], poly[(k + 1) % poly.size()])
		best = minf(best, c.distance_to(e))
	return best


func sample(_t: float, sample: Dictionary) -> void:
	_joints = null
	var rows: Array = []
	for i in _bodies.size():
		var n: Object = _bodies[i][0].get_ref()
		if n == null and _frames[i].is_empty():
			continue
		rows.append({"name": _bodies[i][1], "frames": _frames[i]})
		_frames[i] = []
	sample["rows"] = rows
	sample["gravity"] = float(ProjectSettings.get_setting("physics/3d/default_gravity", 9.8))
