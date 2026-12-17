package harbor

import "testing"

func TestLowWaterWaitsForMorning(t *testing.T) {
	if Notify("low", 23) {
		t.Fatal("low water at night should wait")
	}
}
