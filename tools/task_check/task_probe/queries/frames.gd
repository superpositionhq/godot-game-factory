extends "../query.gd"
## Consecutive viewport frames, retained as aggregates and the previous rectangle's RGB bytes.

var _rect: Array = []
var _against: Array = []
var _from := 0.0
var _diff := 8
var _count := 120
var _frames := 0
var _pairs := 0
var _size := Vector2i.ZERO
var _previous := PackedByteArray()
var _changed_max := 0.0
var _changed_sum := 0.0
var _luma_sum := 0.0
var _luma_min := 255.0
var _luma_max := 0.0
var _last_luma := 0.0
var _drop_max := 0.0
var _rise_max := 0.0
var _rgb := Vector3.ZERO
var _against_rgb := Vector3.ZERO


func load_query() -> void:
	_rect = Find.numbers(def.get("rect"), 4)
	if _rect.size() != 4:
		_rect = [0.0, 0.0, 1.0, 1.0]
	_against = Find.numbers(def.get("against"), 4)
	_from = maxf(Find.num(def, "from", 0.0), 0.0)
	_diff = clampi(int(Find.num(def, "diff", 8.0)), 0, 255)
	_count = clampi(int(Find.num(def, "count", 120.0)), 2, 1200)


func wants_frame(t: float) -> bool:
	return t >= _from and _frames < _count


func _region(image: Image, rect: Array) -> PackedByteArray:
	var w := image.get_width()
	var h := image.get_height()
	var x0 := clampi(floori(rect[0] * w), 0, w - 1)
	var y0 := clampi(floori(rect[1] * h), 0, h - 1)
	var x1 := clampi(ceili(rect[2] * w), x0 + 1, w)
	var y1 := clampi(ceili(rect[3] * h), y0 + 1, h)
	return image.get_region(Rect2i(x0, y0, x1 - x0, y1 - y0)).get_data()


func _colour(data: PackedByteArray) -> Vector3:
	var r := 0
	var g := 0
	var b := 0
	for i in range(0, data.size(), 3):
		r += data[i]
		g += data[i + 1]
		b += data[i + 2]
	return Vector3(r, g, b) * (3.0 / data.size())


func capture(image: Image) -> void:
	var data := _region(image, _rect)
	var rgb := _colour(data)
	var luma := 0.2126 * rgb.x + 0.7152 * rgb.y + 0.0722 * rgb.z
	if _frames > 0 and image.get_size() == _size:
		var changed := 0
		for i in range(0, data.size(), 3):
			var diff := maxi(absi(data[i] - _previous[i]), absi(data[i + 1] - _previous[i + 1]))
			if maxi(diff, absi(data[i + 2] - _previous[i + 2])) > _diff:
				changed += 1
		var share := (3.0 * changed) / data.size()
		_changed_sum += share
		_changed_max = maxf(_changed_max, share)
		var step := (luma - _last_luma) / maxf(1.0, _last_luma)
		_drop_max = maxf(_drop_max, -step)
		_rise_max = maxf(_rise_max, step)
		_pairs += 1
	_size = image.get_size()
	_frames += 1
	_previous = data if _frames < _count else PackedByteArray()
	_rgb += rgb
	_luma_sum += luma
	_luma_min = minf(_luma_min, luma)
	_luma_max = maxf(_luma_max, luma)
	_last_luma = luma
	if not _against.is_empty():
		_against_rgb += _colour(_region(image, _against))


func sample(_t: float, row: Dictionary) -> void:
	var value := {"frames": _frames}
	if _frames > 0:
		value["r"] = _rgb.x / _frames
		value["g"] = _rgb.y / _frames
		value["b"] = _rgb.z / _frames
		value["luma_mean"] = _luma_sum / _frames
		value["luma_min"] = _luma_min
		value["luma_max"] = _luma_max
		value["swing"] = (_luma_max - _luma_min) / maxf(1.0, _luma_max)
		if not _against.is_empty():
			var difference := (_rgb - _against_rgb).abs()
			value["gap"] = maxf(difference.x, maxf(difference.y, difference.z)) / _frames
	if _pairs > 0:
		value["changed_mean"] = _changed_sum / _pairs
		value["changed_max"] = _changed_max
		value["drop_max"] = _drop_max
		value["rise_max"] = _rise_max
		value["step_max"] = maxf(_drop_max, _rise_max)
	row["value"] = value
