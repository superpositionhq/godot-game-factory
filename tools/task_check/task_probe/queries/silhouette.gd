extends "../query.gd"
## silhouette: what `select` matches drawn alone from the game's camera (Lab game grader 1.52.0; contract section 3,
## "silhouette"). Its drawn parts get render layer 32 for one frame (as drawn's do) and the probe's own camera, in a
## SubViewport that shares the game's 3D world and sees layer 32 alone, draws them from the game camera's place with
## its view widened twice over each way (tangents doubled), so what falls just outside the frame is counted too. The
## image is read when the frame is drawn (frame_drawn), the layers given back.
## "value": {"pixels" (drawn inside the camera's frame), "outside" (drawn past it), "bbox" [u0, v0, u1, v1] (in the
## camera's frame fractions; null when nothing is drawn), "size" [w, h] (the camera frame's pixels)};
## {"capped": true} past 1024 parts; null without a 3D camera, headless, or with nothing selected.

const LAYER := 1 << 31
const WIDE := 256  ## pixels across the camera's own frame at most (the image is twice that)
const CAP := 1024

var _select: Dictionary = {}
var _view: SubViewport
var _camera: Camera3D
var _tagged: Array = []
var _pending: Dictionary = {}
var _size := Vector2i.ZERO


func load_query() -> void:
	_select = Find.obj(def, "select")
	if _select.is_empty():
		probe.error("silhouette %s: no select" % id)


func sample(_t: float, sample: Dictionary) -> void:
	sample["value"] = null
	_pending = {}
	var view: Node = probe.view()
	if _select.is_empty() or not (view is Camera3D):
		return
	if DisplayServer.get_name() == "headless":
		probe.error("silhouette %s: this play draws nothing (headless): silhouette has no value" % id)
		return
	var cam := view as Camera3D
	var parts: Array = []
	for n in Find.objects(_select):
		for p in Find.parts(n, false):
			if p is GeometryInstance3D and not Find.is_own(p) and not parts.has(p):
				parts.append(p)
	if parts.size() > CAP:
		sample["value"] = {"capped": true}
		return
	if parts.is_empty():
		return
	var shown := cam.get_viewport().get_visible_rect().size
	var scale := minf(1.0, WIDE / maxf(shown.x, 1.0))
	_size = Vector2i(maxi(1, int(round(shown.x * scale))), maxi(1, int(round(shown.y * scale))))
	_build(cam)
	for part in parts:
		var g := part as GeometryInstance3D
		_tagged.append([weakref(g), g.layers & LAYER != 0])
		g.layers = g.layers | LAYER
	_view.render_target_update_mode = SubViewport.UPDATE_ONCE
	_pending = sample


func needs_frame() -> bool:
	return not _pending.is_empty()


func frame_drawn(_image: Image, sample: Dictionary) -> void:
	for tagged: Array in _tagged:
		var g: Object = (tagged[0] as WeakRef).get_ref()
		if g != null and not tagged[1]:
			(g as GeometryInstance3D).layers = (g as GeometryInstance3D).layers & ~LAYER
	_tagged.clear()
	if _pending.is_empty():
		return
	_pending = {}
	var image := _view.get_texture().get_image()
	if image == null or image.is_empty():
		return
	if image.is_compressed():
		image.decompress()
	image.convert(Image.FORMAT_RGBA8)
	var w := image.get_width()
	var h := image.get_height()
	var bytes := image.get_data()
	var inside := 0
	var outside := 0
	var lo := Vector2i(w, h)
	var hi := Vector2i(-1, -1)
	for y in h:
		for x in w:
			if bytes[(y * w + x) * 4 + 3] == 0:
				continue
			lo = Vector2i(mini(lo.x, x), mini(lo.y, y))
			hi = Vector2i(maxi(hi.x, x), maxi(hi.y, y))
			if x >= w / 4 and x < w / 4 + _size.x and y >= h / 4 and y < h / 4 + _size.y:
				inside += 1
			else:
				outside += 1
	var bbox: Variant = null
	if hi.x >= 0:
		# image pixels -> the camera frame's fractions: the frame is the middle half of the image each way
		bbox = [(lo.x - w / 4.0) / _size.x, (lo.y - h / 4.0) / _size.y, (hi.x + 1 - w / 4.0) / _size.x,
			(hi.y + 1 - h / 4.0) / _size.y]
	sample["value"] = {"pixels": float(inside), "outside": float(outside), "bbox": bbox, "size": [_size.x, _size.y]}


func _build(cam: Camera3D) -> void:
	if _view == null:
		var rig := Node.new()
		rig.name = "Silhouette_" + id
		probe.add_child(rig)
		_view = SubViewport.new()
		_view.transparent_bg = true
		_view.msaa_3d = Viewport.MSAA_DISABLED
		_view.screen_space_aa = Viewport.SCREEN_SPACE_AA_DISABLED
		_view.use_taa = false
		_view.render_target_update_mode = SubViewport.UPDATE_DISABLED
		var env := Environment.new()
		env.background_mode = Environment.BG_CLEAR_COLOR
		env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
		env.ambient_light_color = Color.WHITE
		env.reflected_light_source = Environment.REFLECTION_SOURCE_DISABLED
		_camera = Camera3D.new()
		_camera.cull_mask = LAYER
		_camera.environment = env
		_camera.attributes = CameraAttributesPractical.new()
		_camera.compositor = Compositor.new()
		_view.add_child(_camera)
		rig.add_child(_view)
		_camera.current = true
	_view.world_3d = cam.get_world_3d()
	_view.size = _size * 2
	_camera.global_transform = cam.global_transform
	_camera.keep_aspect = cam.keep_aspect
	_camera.near = cam.near
	_camera.far = cam.far
	_camera.h_offset = cam.h_offset
	_camera.v_offset = cam.v_offset
	if cam.projection == Camera3D.PROJECTION_ORTHOGONAL:
		_camera.projection = Camera3D.PROJECTION_ORTHOGONAL
		_camera.size = cam.size * 2.0
	else:
		_camera.projection = Camera3D.PROJECTION_PERSPECTIVE
		_camera.fov = rad_to_deg(2.0 * atan(2.0 * tan(deg_to_rad(cam.fov) / 2.0)))
