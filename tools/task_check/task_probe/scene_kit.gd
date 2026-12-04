extends RefCounted
## What the scene composition queries share (Lab game grader 1.52.0; contract section 3, "frame", "sight",
## "shapes", "coverage", "silhouette"): a select's drawn boxes and their lattice points, the rays they are aimed at,
## the camera as the checker projects with it, each body's collision shapes, and the light at a point. Every number
## the checker reads is worked out of these by game_grader/scene.py; this file only reads the scene.

const Find := preload("find.gd")
const CAP := 64  ## boxes, or objects with shapes, a query reads at most: past that it says "capped" and has no value
const RAYS := 512  ## rays a sample casts at most (frame, sight): past that every n-th lattice point is aimed at
const LATTICE := [-0.8, 0.0, 0.8]  ## a box's lattice points as fractions of its half sizes (scene.py LATTICE)
const MAX_THROUGH := 32  ## colliders a ray is traced through at most before it gives up


static func space(probe: Node) -> PhysicsDirectSpaceState3D:
	## the 3D physics space of the game's world: its camera's, else the window's; null when it can't be read
	var view: Node = probe.view()
	var world: World3D = (view as Camera3D).get_world_3d() if view is Camera3D else probe.get_tree().root.world_3d
	return world.direct_space_state if world != null else null


static func boxes(nodes: Array) -> Variant:
	## the drawn boxes of `nodes` (every shown VisualInstance3D at or below each, lights aside): [{c, x, y, z}] as
	## oriented boxes (a centre and three half-size axes, world units), or null past CAP
	var out: Array = []
	for n: Node in nodes:
		for p in Find.parts(n, false):
			if not (p is VisualInstance3D) or p is Light3D or not Find.shown(p):
				continue
			var local := (p as VisualInstance3D).get_aabb()
			if local.size == Vector3.ZERO:
				continue
			out.append(oriented((p as Node3D).global_transform, local.get_center(), local.size / 2.0))
			if out.size() > CAP:
				return null
	return out


static func oriented(xf: Transform3D, centre: Vector3, half: Vector3) -> Dictionary:
	## a local box (centre, half sizes) under a transform, as {c, x, y, z} in the world
	var b := xf.basis
	return {"c": vec(xf * centre), "x": vec(b.x * half.x), "y": vec(b.y * half.y), "z": vec(b.z * half.z)}


static func vec(v: Vector3) -> Array:
	return [v.x, v.y, v.z]


static func lattice(boxes: Array) -> Array[Vector3]:
	## every box's 27 lattice points, in box order
	var out: Array[Vector3] = []
	for b: Dictionary in boxes:
		var c := Find.vec3(b["c"])
		var x := Find.vec3(b["x"])
		var y := Find.vec3(b["y"])
		var z := Find.vec3(b["z"])
		for i: float in LATTICE:
			for j: float in LATTICE:
				for k: float in LATTICE:
					out.append(c + x * i + y * j + z * k)
	return out


static func thinned(points: Array[Vector3]) -> Array[Vector3]:
	## at most RAYS of `points`, evenly picked
	if points.size() <= RAYS:
		return points
	var out: Array[Vector3] = []
	var step := float(points.size()) / RAYS
	for i in RAYS:
		out.append(points[int(i * step)])
	return out


static func owned_rids(nodes: Array) -> Array[RID]:
	## the collision objects at or below `nodes`: what a ray aimed at them sees through
	var out: Array[RID] = []
	for n: Node in nodes:
		if n == null:
			continue
		var stack: Array[Node] = [n]
		while not stack.is_empty():
			var at: Node = stack.pop_back()
			if at is CollisionObject3D:
				out.append((at as CollisionObject3D).get_rid())
			stack.append_array(at.get_children())
	return out


static func blocked(state: PhysicsDirectSpaceState3D, from: Vector3, to: Vector3, skip: Array[RID]) -> bool:
	## whether a ray from `from` to `to` meets a physics body that isn't one of `skip` (areas never)
	if from.distance_squared_to(to) < 1e-10:
		return false
	var ray := PhysicsRayQueryParameters3D.create(from, to)
	ray.collide_with_areas = false
	ray.exclude = skip
	var hit := state.intersect_ray(ray)
	return not hit.is_empty()


static func camera(cam: Camera3D) -> Dictionary:
	## the camera as scene.py projects with it: {at, forward, right, up, tan: [x, y]} (tangents of the half angles),
	## or "ortho": [half width, half height]
	var basis := cam.global_basis.orthonormalized()
	var size := cam.get_viewport().get_visible_rect().size
	var aspect := size.x / maxf(size.y, 1.0)
	var out := {"at": vec(cam.global_position), "forward": vec(-basis.z), "right": vec(basis.x), "up": vec(basis.y)}
	var height_kept := cam.keep_aspect == Camera3D.KEEP_HEIGHT
	if cam.projection == Camera3D.PROJECTION_ORTHOGONAL:
		var half := cam.size / 2.0
		out["ortho"] = [half * aspect, half] if height_kept else [half, half / aspect]
	else:
		var t := tan(deg_to_rad(cam.fov) / 2.0)
		out["tan"] = [t * aspect, t] if height_kept else [t, t / aspect]
	return out


static func in_view(cam: Camera3D, p: Vector3) -> bool:
	if cam.is_position_behind(p):
		return false
	return Rect2(Vector2.ZERO, cam.get_viewport().get_visible_rect().size).has_point(cam.unproject_position(p))


static func shapes(n: Node) -> Array:
	## a node's collision shapes (every enabled CollisionShape3D of a physics body at or below it; areas aside), each
	## {c, x, y, z, r}: a box, a segment (a capsule) or a point (a sphere) swept by a radius; a cylinder, convex,
	## concave or height map shape as its box; an endless plane left out. A node with none: each shown drawn part's box,
	## turned with it
	var out: Array = []
	for p in Find.parts(n, true):
		if not (p is CollisionShape3D) or (p as CollisionShape3D).disabled or (p as CollisionShape3D).shape == null:
			continue
		var holder := p.get_parent()
		while holder != null and not (holder is CollisionObject3D):
			holder = holder.get_parent()
		if holder == null or holder is Area3D:
			continue
		var xf := (p as Node3D).global_transform
		var scale := xf.basis.get_scale().abs()
		var big := maxf(scale.x, maxf(scale.y, scale.z))
		var shape := (p as CollisionShape3D).shape
		var row: Dictionary
		if shape is BoxShape3D:
			row = oriented(xf, Vector3.ZERO, (shape as BoxShape3D).size / 2.0)
			row["r"] = 0.0
		elif shape is SphereShape3D:
			row = oriented(xf, Vector3.ZERO, Vector3.ZERO)
			row["r"] = (shape as SphereShape3D).radius * big
		elif shape is CapsuleShape3D:
			var cap := shape as CapsuleShape3D
			var r := cap.radius * maxf(scale.x, scale.z)
			row = oriented(xf, Vector3.ZERO, Vector3(0.0, maxf(cap.height / 2.0 - cap.radius, 0.0), 0.0))
			row["r"] = r
		elif shape is WorldBoundaryShape3D:
			continue
		else:
			var mesh := shape.get_debug_mesh()
			if mesh == null:
				continue
			var local := mesh.get_aabb()
			row = oriented(xf, local.get_center(), local.size / 2.0)
			row["r"] = 0.0
		out.append(row)
	if not out.is_empty():
		return out
	# none: each drawn part by its own box, turned with it (a node the game makes solid by its own code)
	for p in Find.parts(n, false):
		if not (p is GeometryInstance3D) or Find.is_own(p):
			continue
		var local := (p as GeometryInstance3D).get_aabb()
		if local.size == Vector3.ZERO:
			continue
		var row := oriented((p as Node3D).global_transform, local.get_center(), local.size / 2.0)
		row["r"] = 0.0
		out.append(row)
	return out


static func light_at(probe: Node, state: PhysicsDirectSpaceState3D, p: Vector3) -> float:
	## the light reaching `p`, in Godot's light units: each shown light's energy x its colour's luminance x Godot's
	## distance and cone attenuation (a directional light none); a light that casts shadows is stopped (all but its
	## shadow opacity's share) by a body between it and the point (its own body aside); plus the environment's ambient
	## light where it is a colour (its energy x its colour's luminance)
	var total := 0.0
	for n in Find.all_nodes():
		if not (n is Light3D) or Find.is_own(n) or not Find.shown(n):
			continue
		var light := n as Light3D
		if light.light_energy <= 0.0 or light.editor_only:
			continue
		var c := light.light_energy * Find.luminance(light.light_color)
		var from: Vector3
		if light is DirectionalLight3D:
			from = p + light.global_basis.z.normalized() * 2000.0
		else:
			var lp := light.global_position
			var d := lp.distance_to(p)
			var reach := (light as OmniLight3D).omni_range if light is OmniLight3D else (light as SpotLight3D).spot_range
			var decay := (light as OmniLight3D).omni_attenuation if light is OmniLight3D \
				else (light as SpotLight3D).spot_attenuation
			if d >= reach or reach <= 0.0:
				continue
			var window := pow(maxf(1.0 - pow(d / reach, 4.0), 0.0), 2.0)
			c *= window * pow(maxf(d, 0.0001), -decay)
			if light is SpotLight3D:
				var spot := light as SpotLight3D
				var cos_angle := (p - lp).normalized().dot(-light.global_basis.z.normalized()) if d > 1e-6 else 1.0
				var cos_cone := cos(deg_to_rad(spot.spot_angle))
				if cos_angle < cos_cone:
					continue
				var rim := maxf(0.0001, (1.0 - cos_angle) / maxf(1.0 - cos_cone, 1e-6))
				c *= 1.0 - pow(rim, spot.spot_angle_attenuation)
			from = lp
		if c <= 0.0:
			continue
		if light.shadow_enabled and state != null:
			var own: Array[RID] = []
			if light.get_parent() is CollisionObject3D:
				own = owned_rids([light.get_parent()])
			if blocked(state, p, from, own):
				c *= 1.0 - light.shadow_opacity
		total += c
	var env := _environment(probe)
	if env != null and env.ambient_light_source == Environment.AMBIENT_SOURCE_COLOR:
		total += env.ambient_light_energy * Find.luminance(env.ambient_light_color)
	return total


static func _environment(probe: Node) -> Environment:
	var view: Node = probe.view()
	if view is Camera3D and (view as Camera3D).environment != null:
		return (view as Camera3D).environment
	var world: World3D = (view as Camera3D).get_world_3d() if view is Camera3D else probe.get_tree().root.world_3d
	return world.environment if world != null else null
