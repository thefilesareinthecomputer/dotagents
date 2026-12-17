// Package harbor sends warnings to harbor masters.
package harbor

const QuietHoursStart = 23

// Notify reports whether a warning goes out now.
func Notify(band string, hour int) bool {
	if band == "low" && hour >= QuietHoursStart {
		return false
	}
	return band != "normal"
}
