#pragma once

namespace esphome {
namespace ac_hi {

// Allow independent control of Display LED and command confirmation sound
// (so users can keep both Display LED OFF and Command Sound OFF at night).
constexpr bool led_sound_safe_command_sound(bool /*led_on*/, bool requested_sound_on) {
  return requested_sound_on;
}

}  // namespace ac_hi
}  // namespace esphome
