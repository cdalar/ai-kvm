// A second, relative mouse used only for the jiggle: it nudges the pointer
// from wherever it is, which the absolute mouse cannot do. The core's
// USBHIDRelativeMouse can't sit next to USBHIDAbsoluteMouse (both use report
// ID 2, and only the first mouse object registers), so this has its own ID.
#pragma once
#include "USBHID.h"

static const uint8_t NUDGE_REPORT_ID = 7;  // after the core's IDs (1..6)
static const uint8_t NUDGE_DESC[] = {TUD_HID_REPORT_DESC_MOUSE(HID_REPORT_ID(NUDGE_REPORT_ID))};

class NudgeMouse : public USBHIDDevice {
public:
  NudgeMouse() { USBHID::addDevice(this, sizeof(NUDGE_DESC)); }
  void begin() { hid.begin(); }
  uint16_t _onGetDescriptor(uint8_t *dst) override {
    memcpy(dst, NUDGE_DESC, sizeof(NUDGE_DESC));
    return sizeof(NUDGE_DESC);
  }
  bool move(int8_t dx, int8_t dy) {
    hid_mouse_report_t r = {.buttons = 0, .x = dx, .y = dy, .wheel = 0, .pan = 0};
    return hid.SendReport(NUDGE_REPORT_ID, &r, sizeof(r));
  }

private:
  USBHID hid;
};
