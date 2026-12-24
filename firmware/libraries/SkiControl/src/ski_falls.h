// Fall detection from the StickS3 IMU (pure C++17, port of code/falls.py).
#pragma once

#include <math.h>
#include <stdint.h>

#include "ski_config.h"

namespace ski_ctl {

struct Vec3 {
  float x, y, z;
};

inline float vecMag(const Vec3& v) {
  return sqrtf(v.x * v.x + v.y * v.y + v.z * v.z);
}

inline float vecDot(const Vec3& a, const Vec3& b) {
  return a.x * b.x + a.y * b.y + a.z * b.z;
}

inline Vec3 vecCross(const Vec3& a, const Vec3& b) {
  return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}

inline Vec3 vecUnit(const Vec3& v) {
  const float m = vecMag(v);
  if (m <= 1e-6f) return {0.0f, 0.0f, 1.0f};
  return {v.x / m, v.y / m, v.z / m};
}

enum FallMode : uint8_t {
  kFallOff = 1,
  kFallImpact = 2,
  kFallFreefallImpact = 3,
  kFallImpactThenStill = 4,
  kFallSpinImpact = 5,
  kFallVerticalDrop = 6,
};

struct FallParams {
  uint32_t alarm_ms = ski_cfg::kFallAlarmMs;
  bool require_moving = ski_cfg::kFallRequireMoving;
  uint32_t move_bucket_ms = ski_cfg::kFallMoveBucketMs;
  uint8_t move_skip_buckets = ski_cfg::kFallMoveSkipBuckets;
  uint8_t move_window_buckets = ski_cfg::kFallMoveWindowBuckets;
  uint8_t move_min_active_buckets = ski_cfg::kFallMoveMinActiveBuckets;
  float move_accel_delta_g = ski_cfg::kFallMoveAccelDeltaG;
  float move_gyro_dps = ski_cfg::kFallMoveGyroDps;
  float impact_g = ski_cfg::kFallImpactG;
  float freefall_g = ski_cfg::kFallFreefallG;
  uint32_t freefall_ms = ski_cfg::kFallFreefallMs;
  float spin_dps = ski_cfg::kFallSpinDps;
  uint32_t lead_up_ms = ski_cfg::kFallLeadUpMs;
  float still_tolerance_g = ski_cfg::kFallStillToleranceG;
  uint32_t still_ms = ski_cfg::kFallStillMs;
  uint32_t still_within_ms = ski_cfg::kFallStillWithinMs;
  float drop_speed = ski_cfg::kFallDropSpeed;
  uint32_t drop_forget_ms = ski_cfg::kFallDropForgetMs;
  uint32_t up_smoothing_ms = ski_cfg::kFallUpSmoothingMs;
};

class FallAlarm {
 public:
  explicit FallAlarm(uint8_t mode = kFallOff, const FallParams& params = FallParams())
      : params_(params) {
    setMode(mode);
  }

  void setMode(uint8_t mode) {
    mode_ = (mode >= kFallOff && mode <= kFallVerticalDrop) ? mode : kFallOff;
    reset();
  }

  uint8_t mode() const { return mode_; }

  void reset() {
    alarm_active_ = false;
    alarm_start_ms_ = 0;
    alarm_until_ms_ = 0;
    have_weightless_ = false;
    have_freefall_ = false;
    freefall_was_moving_ = false;
    have_impact_ = false;
    impact_was_moving_ = false;
    have_still_ = false;
    have_spin_ = false;
    have_drop_last_ = false;
    vertical_speed_ = 0.0f;
    up_ = {0.0f, 0.0f, 1.0f};
    have_move_bucket_ = false;
    move_bucket_idx_ = 0;
    for (uint8_t i = 0; i < kMoveRingSize; ++i) move_ring_[i] = 0;
  }

  void cancel() { alarm_active_ = false; }
  uint32_t alarmStartMs() const { return alarm_start_ms_; }

  // Returns true while the fall alarm is active.
  bool update(const Vec3& accel, const Vec3& gyro, uint32_t now_ms) {
    recordMotion(accel, gyro, now_ms);
    if (detect(accel, gyro, now_ms)) {
      if (!alarm_active_) alarm_start_ms_ = now_ms;
      alarm_active_ = true;
      alarm_until_ms_ = now_ms + params_.alarm_ms;
    }
    if (alarm_active_ && static_cast<int32_t>(now_ms - alarm_until_ms_) >= 0) {
      alarm_active_ = false;
    }
    return alarm_active_;
  }

 private:
  static constexpr float kGravity = 9.81f;
  static constexpr float kDegToRad = 3.14159265f / 180.0f;
  static constexpr uint8_t kMoveRingSize = 16;

  void recordMotion(const Vec3& accel, const Vec3& gyro, uint32_t now_ms) {
    if (params_.move_bucket_ms == 0) return;
    const uint32_t b = now_ms / params_.move_bucket_ms;
    if (!have_move_bucket_) {
      have_move_bucket_ = true;
      move_bucket_idx_ = b;
      for (uint8_t i = 0; i < kMoveRingSize; ++i) move_ring_[i] = 0;
    } else if (b != move_bucket_idx_) {
      const uint32_t adv = b - move_bucket_idx_;
      if (adv >= kMoveRingSize) {
        for (uint8_t i = 0; i < kMoveRingSize; ++i) move_ring_[i] = 0;
        move_bucket_idx_ = b;
      } else {
        for (uint32_t i = 0; i < adv; ++i) {
          move_bucket_idx_++;
          move_ring_[move_bucket_idx_ % kMoveRingSize] = 0;
        }
      }
    }
    if (fabsf(vecMag(accel) - 1.0f) >= params_.move_accel_delta_g ||
        vecMag(gyro) >= params_.move_gyro_dps) {
      move_ring_[move_bucket_idx_ % kMoveRingSize] = 1;
    }
  }

  bool wasMovingBeforeDrop() const {
    if (!params_.require_moving) return true;
    if (!have_move_bucket_) return false;
    uint8_t active = 0;
    const uint8_t end_k = static_cast<uint8_t>(params_.move_skip_buckets + params_.move_window_buckets);
    for (uint8_t k = params_.move_skip_buckets; k < end_k && k < kMoveRingSize; ++k) {
      const uint32_t idx = move_bucket_idx_ - k;
      if (move_ring_[idx % kMoveRingSize]) active++;
    }
    return active >= params_.move_min_active_buckets;
  }

  bool detect(const Vec3& accel, const Vec3& gyro, uint32_t now_ms) {
    switch (mode_) {
      case kFallOff:
        return false;

      case kFallImpact:
        return vecMag(accel) > params_.impact_g && wasMovingBeforeDrop();

      case kFallFreefallImpact: {
        const float total = vecMag(accel);
        if (total < params_.freefall_g) {
          if (!have_weightless_) {
            have_weightless_ = true;
            weightless_since_ms_ = now_ms;
            freefall_was_moving_ = wasMovingBeforeDrop();
          }
          if (now_ms - weightless_since_ms_ >= params_.freefall_ms) {
            have_freefall_ = true;
            last_freefall_ms_ = now_ms;
          }
        } else {
          have_weightless_ = false;
        }
        const bool recent = have_freefall_ && (now_ms - last_freefall_ms_ <= params_.lead_up_ms);
        if (total > params_.impact_g && recent) {
          have_freefall_ = false;
          return freefall_was_moving_ || wasMovingBeforeDrop();
        }
        return false;
      }

      case kFallImpactThenStill: {
        const float total = vecMag(accel);
        if (total > params_.impact_g) {
          have_impact_ = true;
          impact_at_ms_ = now_ms;
          impact_was_moving_ = wasMovingBeforeDrop();
          have_still_ = false;
          return false;
        }
        if (!have_impact_) return false;
        if (fabsf(total - 1.0f) <= params_.still_tolerance_g) {
          if (!have_still_) {
            have_still_ = true;
            still_since_ms_ = now_ms;
          }
          if (now_ms - still_since_ms_ >= params_.still_ms) {
            have_impact_ = false;
            have_still_ = false;
            return impact_was_moving_;
          }
        } else {
          have_still_ = false;
          if (now_ms - impact_at_ms_ > params_.still_within_ms) {
            have_impact_ = false;
          }
        }
        return false;
      }

      case kFallSpinImpact: {
        if (vecMag(gyro) > params_.spin_dps) {
          have_spin_ = true;
          last_spin_ms_ = now_ms;
        }
        const bool recent = have_spin_ && (now_ms - last_spin_ms_ <= params_.lead_up_ms);
        if (vecMag(accel) > params_.impact_g && recent) {
          have_spin_ = false;
          return wasMovingBeforeDrop();
        }
        return false;
      }

      case kFallVerticalDrop: {
        if (!have_drop_last_) {
          up_ = vecUnit(accel);
          drop_last_ms_ = now_ms;
          have_drop_last_ = true;
          return false;
        }
        const int32_t step_ms = static_cast<int32_t>(now_ms - drop_last_ms_);
        drop_last_ms_ = now_ms;
        if (step_ms <= 0) return false;
        const float step_s = static_cast<float>(step_ms) / 1000.0f;

        const Vec3 spin = {gyro.x * kDegToRad, gyro.y * kDegToRad, gyro.z * kDegToRad};
        const Vec3 turn = vecCross(spin, up_);
        up_ = {up_.x - turn.x * step_s, up_.y - turn.y * step_s, up_.z - turn.z * step_s};

        if (fabsf(vecMag(accel) - 1.0f) < 0.2f) {
          float blend = static_cast<float>(step_ms) / static_cast<float>(params_.up_smoothing_ms);
          if (blend > 1.0f) blend = 1.0f;
          const Vec3 grav_up = vecUnit(accel);
          up_ = {
              up_.x + (grav_up.x - up_.x) * blend,
              up_.y + (grav_up.y - up_.y) * blend,
              up_.z + (grav_up.z - up_.z) * blend,
          };
        }
        up_ = vecUnit(up_);

        const float vertical_g = vecDot(accel, up_) - 1.0f;
        vertical_speed_ += vertical_g * kGravity * step_s;
        float decay = 1.0f - static_cast<float>(step_ms) / static_cast<float>(params_.drop_forget_ms);
        if (decay < 0.0f) decay = 0.0f;
        vertical_speed_ *= decay;

        if (vertical_speed_ < -params_.drop_speed) {
          vertical_speed_ = 0.0f;
          return wasMovingBeforeDrop();
        }
        return false;
      }

      default:
        return false;
    }
  }

  FallParams params_;
  uint8_t mode_ = kFallOff;
  bool alarm_active_ = false;
  uint32_t alarm_start_ms_ = 0;
  uint32_t alarm_until_ms_ = 0;

  bool have_weightless_ = false;
  uint32_t weightless_since_ms_ = 0;
  bool have_freefall_ = false;
  uint32_t last_freefall_ms_ = 0;
  bool freefall_was_moving_ = false;

  bool have_impact_ = false;
  uint32_t impact_at_ms_ = 0;
  bool impact_was_moving_ = false;
  bool have_still_ = false;
  uint32_t still_since_ms_ = 0;

  bool have_spin_ = false;
  uint32_t last_spin_ms_ = 0;

  bool have_drop_last_ = false;
  uint32_t drop_last_ms_ = 0;
  Vec3 up_ = {0.0f, 0.0f, 1.0f};
  float vertical_speed_ = 0.0f;

  bool have_move_bucket_ = false;
  uint32_t move_bucket_idx_ = 0;
  uint8_t move_ring_[kMoveRingSize] = {};
};

}  // namespace ski_ctl
