/*
    devices.h — the engine's own devices: effects that run inside the engine, with no plugin
    behind them. They exist so that sets using a DAW's stock devices sound right in the sandbox.

      Dsp            one device: built from {name: value} in real units; an effect processes
                     stereo in place, an instrument is told of each note and adds its sound
      NativeDevice   the one Tracktion plugin type that carries any of them (state: kind, params)
      make, problem  a device by the name of its kind; what is wrong with a kind or its params

    Kinds:
      passthrough    leaves the audio alone (analysers, meters)
      utility        channel mode, polarity, width, mono, bass mono, balance, gain, DC filter, mute
      eq             up to any number of bands (cuts, shelves, bell, notch), output gain, gain scale
      compressor     peak or RMS, knee, look-ahead, sidechain EQ, optionally keyed from another track
      saturator      drive into one of six curves, DC filter, output clip
      ducker         fades the track out around each hit of a key from another track
      sampler        an instrument: plays one audio file from notes (one-shots and drum hits)

    Each is written from published filter maths and from measurements of audio in and out;
    daw_bench/device_match scores them against recordings of the devices they stand in for.
    Included by engine_host.h.
*/
#pragma once

#include <cmath>
#include <memory>
#include <vector>

namespace native
{
static constexpr double pi = 3.14159265358979323846;

inline double gainOf (double db)                                              { return std::pow (10.0, db / 20.0); }
inline double number (const juce::var& p, const char* name, double fallback)  { return p[name].isVoid() ? fallback : (double) p[name]; }
inline bool flag (const juce::var& p, const char* name, bool fallback)        { return p[name].isVoid() ? fallback : (bool) p[name]; }
inline juce::String text (const juce::var& p, const char* name, const char* fallback)
{
    return p[name].isVoid() ? juce::String (fallback) : p[name].toString();
}

struct Dsp
{
    virtual ~Dsp() = default;
    virtual void process (float* left, float* right, int n) = 0;
    // With a key from another track (a device that takes none just processes).
    virtual void processKeyed (float* left, float* right, const float*, const float*, int n)   { process (left, right, n); }
    // An instrument adds its sound to silence; the host tells it of each note between stretches of process().
    virtual bool instrument() const                 { return false; }
    virtual void noteOn (int, int)                  {}
    virtual void noteOff (int)                      {}
    virtual void allNotesOff()                      {}
};

// Whether a device listens to a key from another track when it is given one.
inline bool takesKey (const juce::String& kind)   { return kind == "compressor" || kind == "ducker"; }

// How late a device's output is, in seconds (a compressor that looks ahead holds the audio back).
inline double latencyOf (const juce::String& kind, const juce::var& params)
{
    if (kind == "ducker")
        return 0.010;                                        // it fades out ahead of each hit of its key
    return kind == "compressor" ? juce::jlimit (0.0, 0.1, number (params, "lookahead_ms", 0.0) / 1000.0) : 0.0;
}

//==============================================================================
// A second-order filter section (transposed direct form II, double precision), two channels.
// The designs are the "Audio EQ Cookbook" ones (R. Bristow-Johnson).
struct Biquad
{
    double b0 = 1, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
    double z1[2] = { 0, 0 }, z2[2] = { 0, 0 };

    inline double tick (double x, int ch)
    {
        const double y = b0 * x + z1[ch];
        z1[ch] = b1 * x - a1 * y + z2[ch];
        z2[ch] = b2 * x - a2 * y;
        return y;
    }

    static Biquad from (double B0, double B1, double B2, double A0, double A1, double A2)
    {
        Biquad f;
        f.b0 = B0 / A0; f.b1 = B1 / A0; f.b2 = B2 / A0; f.a1 = A1 / A0; f.a2 = A2 / A0;
        return f;
    }

    static Biquad lowPass (double rate, double hz, double q)
    {
        const double w = 2 * pi * hz / rate, c = std::cos (w), a = std::sin (w) / (2 * q);
        return from ((1 - c) / 2, 1 - c, (1 - c) / 2, 1 + a, -2 * c, 1 - a);
    }

    static Biquad highPass (double rate, double hz, double q)
    {
        const double w = 2 * pi * hz / rate, c = std::cos (w), a = std::sin (w) / (2 * q);
        return from ((1 + c) / 2, -(1 + c), (1 + c) / 2, 1 + a, -2 * c, 1 - a);
    }

    static Biquad notch (double rate, double hz, double q)
    {
        const double w = 2 * pi * hz / rate, c = std::cos (w), a = std::sin (w) / (2 * q);
        return from (1, -2 * c, 1, 1 + a, -2 * c, 1 - a);
    }

    static Biquad bell (double rate, double hz, double q, double db)
    {
        const double w = 2 * pi * hz / rate, c = std::cos (w), a = std::sin (w) / (2 * q), A = std::pow (10.0, db / 40.0);
        return from (1 + a * A, -2 * c, 1 - a * A, 1 + a / A, -2 * c, 1 - a / A);
    }

    static Biquad lowShelf (double rate, double hz, double q, double db)
    {
        const double w = 2 * pi * hz / rate, c = std::cos (w), A = std::pow (10.0, db / 40.0);
        const double beta = 2 * std::sqrt (A) * std::sin (w) / (2 * q);
        return from (A * ((A + 1) - (A - 1) * c + beta), 2 * A * ((A - 1) - (A + 1) * c), A * ((A + 1) - (A - 1) * c - beta),
                     (A + 1) + (A - 1) * c + beta, -2 * ((A - 1) + (A + 1) * c), (A + 1) + (A - 1) * c - beta);
    }

    static Biquad highShelf (double rate, double hz, double q, double db)
    {
        const double w = 2 * pi * hz / rate, c = std::cos (w), A = std::pow (10.0, db / 40.0);
        const double beta = 2 * std::sqrt (A) * std::sin (w) / (2 * q);
        return from (A * ((A + 1) + (A - 1) * c + beta), -2 * A * ((A - 1) + (A + 1) * c), A * ((A + 1) + (A - 1) * c - beta),
                     (A + 1) - (A - 1) * c + beta, 2 * ((A - 1) - (A + 1) * c), (A + 1) - (A - 1) * c - beta);
    }
};

//==============================================================================
struct Passthrough : Dsp
{
    void process (float*, float*, int) override {}
};

//==============================================================================
// A first-order high-pass with unity gain at the top, for two channels.
struct OnePoleHighPass
{
    static OnePoleHighPass at (double rate, double hz)
    {
        OnePoleHighPass f;
        const double t = std::tan (pi * hz / rate);
        f.r = (1.0 - t) / (1.0 + t);
        f.g = 0.5 * (1.0 + f.r);
        return f;
    }

    double tick (double x, int channel)
    {
        const double y = g * (x - x1[channel]) + r * y1[channel];
        x1[channel] = x;
        y1[channel] = y;
        return y;
    }

    double g = 1, r = 0, x1[2] = { 0, 0 }, y1[2] = { 0, 0 };
};

//==============================================================================
// params: channel_mode "stereo" | "left" | "right" | "swap", invert_left, invert_right,
//         width (1 = unchanged, 0 = mono), mono, bass_mono, bass_mono_hz, balance (-1..1),
//         gain_db, dc_filter, mute.  Applied in that order.
// Fitted to recordings of Live 12.4's Utility (2026-12-06): width scales the side signal only;
// balance is a sine/cosine law that is 0 dB at centre and +3 dB at the ends; bass mono is a
// third-order Butterworth high-pass on the side signal; the DC filter is two first-order
// high-passes at 5 Hz.
struct Utility : Dsp
{
    enum class Mode { stereo, left, right, swap, unknown };

    static Mode modeOf (const juce::var& p)
    {
        const auto name = text (p, "channel_mode", "stereo");
        return name == "stereo" ? Mode::stereo : name == "left" ? Mode::left : name == "right" ? Mode::right
             : name == "swap" ? Mode::swap : Mode::unknown;
    }

    Utility (double rate, const juce::var& p)
        : mode (modeOf (p)), invertLeft (flag (p, "invert_left", false)),
          invertRight (flag (p, "invert_right", false)), mono (flag (p, "mono", false)),
          bassMono (flag (p, "bass_mono", false)), dcFilter (flag (p, "dc_filter", false)),
          width (number (p, "width", 1.0)),
          gain (flag (p, "mute", false) ? 0.0 : gainOf (number (p, "gain_db", 0.0)))
    {
        const double balance = juce::jlimit (-1.0, 1.0, number (p, "balance", 0.0));
        leftGain = std::sqrt (2.0) * std::cos ((balance + 1.0) * pi / 4.0);
        rightGain = std::sqrt (2.0) * std::sin ((balance + 1.0) * pi / 4.0);
        const double bassHz = juce::jlimit (20.0, rate * 0.45, number (p, "bass_mono_hz", 120.0));
        sideHighPass = Biquad::highPass (rate, bassHz, 1.0);          // with the one-pole: third-order Butterworth
        sideOnePole = OnePoleHighPass::at (rate, bassHz);
        dcA = dcB = OnePoleHighPass::at (rate, 5.0);
    }

    void process (float* left, float* right, int n) override
    {
        for (int i = 0; i < n; ++i)
        {
            double l = left[i], r = right[i];
            if (mode == Mode::left)        r = l;
            else if (mode == Mode::right)  l = r;
            else if (mode == Mode::swap)   std::swap (l, r);
            if (invertLeft)   l = -l;
            if (invertRight)  r = -r;
            double mid = 0.5 * (l + r), side = mono ? 0.0 : 0.5 * (l - r) * width;
            if (bassMono)
                side = sideOnePole.tick (sideHighPass.tick (side, 0), 0);
            l = (mid + side) * leftGain * gain;
            r = (mid - side) * rightGain * gain;
            if (dcFilter)
            {
                l = dcB.tick (dcA.tick (l, 0), 0);
                r = dcB.tick (dcA.tick (r, 1), 1);
            }
            left[i] = (float) l;
            right[i] = (float) r;
        }
    }

    const Mode mode;
    const bool invertLeft, invertRight, mono, bassMono, dcFilter;
    const double width, gain;
    double leftGain = 1, rightGain = 1;
    Biquad sideHighPass;
    OnePoleHighPass sideOnePole, dcA, dcB;
};

//==============================================================================
// params: bands [{type, hz, gain_db, q, on}], output_gain_db, scale (multiplies every band's gain),
//         adaptive_q, adaptive_q_factor (1.12), adaptive_q_shelves.
// Types: bell, lowshelf, highshelf, notch, lowcut12, highcut12, lowcut48, highcut48.
// Fitted to recordings of Live 12.4's EQ Eight (2026-12-06): its filters are the cookbook ones;
// Adaptive Q multiplies a bell's Q by factor^(|gain in dB| - 6), boost and cut alike; and a
// shelf's Q knob stands for the cookbook Q of 1/sqrt(2) + log10(Q + 1 - 1/sqrt(2)).
struct Eq : Dsp
{
    Eq (double rate, const juce::var& p) : output (gainOf (number (p, "output_gain_db", 0.0)))
    {
        const double scale = number (p, "scale", 1.0), factor = number (p, "adaptive_q_factor", 1.12);
        const bool adaptive = flag (p, "adaptive_q", false), shelvesToo = adaptive && flag (p, "adaptive_q_shelves", false);
        auto adapted = [factor] (double q, double db) { return q * std::pow (factor, std::abs (db) - 6.0); };
        double steep[4];                                     // an 8th-order Butterworth's sections
        for (int s = 0; s < 4; ++s)
            steep[s] = 0.5 / std::cos (pi * (2 * s + 1) / 16.0);
        if (auto* bands = p["bands"].getArray())
            for (auto& band : *bands)
            {
                if (! flag (band, "on", true))
                    continue;
                const auto type = text (band, "type", "bell");
                const double hz = juce::jlimit (10.0, rate * 0.49, number (band, "hz", 1000.0));
                const double q = juce::jmax (0.05, number (band, "q", 0.7071)), db = number (band, "gain_db", 0.0) * scale;
                const double knob = 0.7071067811865476 + std::log10 (q + 1.0 - 0.7071067811865476);
                const double shelfQ = shelvesToo ? adapted (knob, db) : knob;      // shelvesToo is not measured yet
                if (type == "bell")            sections.push_back (Biquad::bell (rate, hz, adaptive ? adapted (q, db) : q, db));
                else if (type == "lowshelf")   sections.push_back (Biquad::lowShelf (rate, hz, shelfQ, db));
                else if (type == "highshelf")  sections.push_back (Biquad::highShelf (rate, hz, shelfQ, db));
                else if (type == "notch")      sections.push_back (Biquad::notch (rate, hz, q));
                else if (type == "lowcut12")   sections.push_back (Biquad::highPass (rate, hz, q));
                else if (type == "highcut12")  sections.push_back (Biquad::lowPass (rate, hz, q));
                else if (type == "lowcut48" || type == "highcut48")
                    for (int s = 0; s < 4; ++s)       // the Q knob scales all four sections alike (fitted to Live)
                    {
                        const double sq = steep[s] * (1.0 + 0.263195 * std::log (q / 0.7071067811865476));
                        sections.push_back (type == "lowcut48" ? Biquad::highPass (rate, hz, sq) : Biquad::lowPass (rate, hz, sq));
                    }
                else
                    unknown = type;
            }
    }

    void process (float* left, float* right, int n) override
    {
        for (int i = 0; i < n; ++i)
        {
            double l = left[i], r = right[i];
            for (auto& s : sections)
            {
                l = s.tick (l, 0);
                r = s.tick (r, 1);
            }
            left[i] = (float) (l * output);
            right[i] = (float) (r * output);
        }
    }

    std::vector<Biquad> sections;
    const double output;
    juce::String unknown;                                    // a band type this EQ does not have
};

//==============================================================================
// Fitted to recordings of Live 12.4's Compressor (2026-12-06), peak and RMS models with the "Log"
// envelope: the level is read from the sidechain filter's output (mean of the two sides' squares
// through a 24 ms one-pole for RMS; mean of their magnitudes for peak), the curve's knee is twice
// as wide as the Knee setting, the reduction in dB is smoothed by one-poles of the attack and
// release times, and Makeup adds 0.7 x the threshold's depth x (1 - 1/ratio) dB.
// Not covered: the "Lin" envelope, auto release, the Expand model, the legacy models, and a
// sidechain fed from another track. Unverified: the peak level of out-of-phase sides, Output
// with Dry/Wet below 100 %, and sidechain filter types other than the high-pass.
struct Compressor : Dsp
{
    Compressor (double rate, const juce::var& p)
        : threshold (number (p, "threshold_db", 0.0)),
          slope (1.0 - 1.0 / juce::jmax (1.0, number (p, "ratio", 4.0))),
          knee (2.0 * juce::jmax (0.0, number (p, "knee_db", 6.0))),
          rms (text (p, "model", "peak") == "rms"),
          attack (coefficient (rate, number (p, "attack_ms", 1.0) / 1000.0)),
          release (coefficient (rate, number (p, "release_ms", 30.0) / 1000.0)),
          meanSquare (coefficient (rate, 0.024)),
          mix (juce::jlimit (0.0, 1.0, number (p, "mix", 1.0))),
          delay ((size_t) juce::roundToInt (latencyOf ("compressor", p) * rate))
    {
        unknown = rms || text (p, "model", "peak") == "peak" ? juce::String() : text (p, "model", "");
        double makeup = number (p, "output_db", 0.0);
        if (flag (p, "makeup", false))
            makeup += 0.7 * juce::jmax (0.0, -threshold) * slope;
        outGain = gainOf (makeup);
        const juce::var eq = p["sidechain_eq"];
        if (! eq.isVoid())
        {
            const juce::String type = text (eq, "type", "highpass");
            const double hz = juce::jlimit (10.0, 0.49 * rate, number (eq, "hz", 80.0)), q = juce::jmax (0.05, number (eq, "q", 0.7071));
            const double db = number (eq, "gain_db", 0.0);
            filtered = true;
            if (type == "highpass")        filter = Biquad::highPass (rate, hz, q);
            else if (type == "lowpass")    filter = Biquad::lowPass (rate, hz, q);
            else if (type == "bell")       filter = Biquad::bell (rate, hz, q, db);
            else if (type == "lowshelf")   filter = Biquad::lowShelf (rate, hz, q, db);
            else if (type == "highshelf")  filter = Biquad::highShelf (rate, hz, q, db);
            else                           unknown = type;
        }
        held[0].assign (delay + 1, 0.0f);
        held[1].assign (delay + 1, 0.0f);
    }

    static double coefficient (double rate, double seconds)   { return seconds > 0.0 ? 1.0 - std::exp (-1.0 / (seconds * rate)) : 1.0; }

    void process (float* left, float* right, int n) override   { processKeyed (left, right, left, right, n); }

    // The level is read from the key (through the sidechain EQ); the gain lands on left and right.
    void processKeyed (float* left, float* right, const float* keyLeft, const float* keyRight, int n) override
    {
        for (int i = 0; i < n; ++i)
        {
            const double l = filtered ? filter.tick (keyLeft[i], 0) : (double) keyLeft[i];
            const double r = filtered ? filter.tick (keyRight[i], 1) : (double) keyRight[i];
            double level;
            if (rms)
            {
                square += meanSquare * (0.5 * (l * l + r * r) - square);
                level = std::sqrt (square);
            }
            else
                level = 0.5 * (std::abs (l) + std::abs (r));

            const double over = 20.0 * std::log10 (level + 1.0e-30) - threshold;
            double target = 0.0;
            if (knee > 0.0 && over > -0.5 * knee && over < 0.5 * knee)
                target = slope * (over + 0.5 * knee) * (over + 0.5 * knee) / (2.0 * knee);
            else if (over > 0.0)
                target = slope * over;
            reduction += (target > reduction ? attack : release) * (target - reduction);
            if (reduction < 1.0e-9)
                reduction = 0.0;                              // no denormals in a long quiet stretch

            const double wet = 1.0 - mix + mix * outGain * std::pow (10.0, -reduction / 20.0);
            held[0][at] = left[i];
            held[1][at] = right[i];
            at = at == delay ? 0 : at + 1;                    // the oldest sample: `delay` samples back
            left[i] = (float) (held[0][at] * wet);
            right[i] = (float) (held[1][at] * wet);
        }
    }

    const double threshold, slope, knee;
    const bool rms;
    const double attack, release, meanSquare, mix;
    const size_t delay;
    double outGain = 1.0, square = 0.0, reduction = 0.0;
    bool filtered = false;
    Biquad filter;
    std::vector<float> held[2];
    size_t at = 0;
    juce::String unknown;                                    // a model or sidechain filter this compressor does not have
};

//==============================================================================
// Fitted to recordings of Live 12.4's Saturator (2026-12-07 and 08). With its oversampling off, Live's
// device is a curve applied sample by sample: Digital Clip is a clamp, Soft Sine is sin(pi/2 u)
// clamped at 1, Sinoid Fold is the same sine left to fold, Medium Curve is 2u up to 1/3 then
// 1 - (2 - 3u)^2 / 3 up to 2/3, Hard Curve is atan(10u) / atan(10) clamped at 1, and Analog Clip
// is a straight line up to 0.718 and a knee after it (a fitted power curve, within 0.002 of
// Live). The DC filter is two one-pole high-passes at 27.9 Hz before the drive; Soft Clip is the
// Analog Clip curve on the output.
// Not covered: Bass Shaper, Waveshaper, and Colour with any amount set. Measured of Colour: it
// lifts the signal before the curve (Base: a first-order shelf centred on 400 Hz; Depth: a bell
// at Freq) and takes the lift out after, so it does nothing while the curve is a straight line;
// lift, curve, inverse lift nulls single tones to -75 dB but noise only to -16 dB, so Live
// recombines them some other way. Not cloned: Live's oversampling, which delays the top octave
// by up to 1.8 samples and aliases less.
// Unverified: whether Output comes before or after the output clip.
struct Saturator : Dsp
{
    enum class Curve { analog, softSine, medium, hard, sinoidFold, digital, unknown };
    enum class Clip { none, soft, hard, unknown };

    Saturator (double rate, const juce::var& p)
        : curve (curveOf (text (p, "type", "analog_clip"))), clip (clipOf (text (p, "output_clip", "none"))),
          drive (gainOf (number (p, "drive_db", 0.0))), output (gainOf (number (p, "output_db", 0.0))),
          mix (juce::jlimit (0.0, 1.0, number (p, "mix", 1.0))), blockDc (flag (p, "dc_filter", false)),
          first (OnePoleHighPass::at (rate, 27.86)), second (OnePoleHighPass::at (rate, 27.86)) {}

    static Curve curveOf (const juce::String& name)
    {
        if (name == "analog_clip")   return Curve::analog;
        if (name == "soft_sine")     return Curve::softSine;
        if (name == "medium_curve")  return Curve::medium;
        if (name == "hard_curve")    return Curve::hard;
        if (name == "sinoid_fold")   return Curve::sinoidFold;
        if (name == "digital_clip")  return Curve::digital;
        return Curve::unknown;
    }

    static Clip clipOf (const juce::String& name)
    {
        return name == "none" ? Clip::none : name == "soft" ? Clip::soft : name == "hard" ? Clip::hard : Clip::unknown;
    }

    static double analog (double u)
    {
        // fitted on recordings up to u = 13 (2026-12-08): within 0.002 everywhere; Live tops out at 0.9993
        const double edge = 0.71782, power = 12.13229, top = 0.99926, v = std::abs (u);
        if (v < edge)
            return u;
        const double z = juce::jmin (1.0, (v - edge) / (power * (top - edge)));
        return std::copysign (edge + (top - edge) * (1.0 - std::pow (1.0 - z, power)), u);
    }

    double shaped (double u) const
    {
        switch (curve)
        {
            case Curve::softSine:    return std::sin (0.5 * pi * juce::jlimit (-1.0, 1.0, u));
            case Curve::sinoidFold:  return std::sin (0.5 * pi * u);
            case Curve::digital:     return juce::jlimit (-1.0, 1.0, u);
            case Curve::hard:        return std::atan (10.0 * juce::jlimit (-1.0, 1.0, u)) / std::atan (10.0);     // within 0.001
            case Curve::medium:
            {
                const double v = std::abs (u);
                return std::copysign (v < 1.0 / 3.0 ? 2.0 * v : v < 2.0 / 3.0 ? (3.0 - (2.0 - 3.0 * v) * (2.0 - 3.0 * v)) / 3.0 : 1.0, u);
            }
            default:                 return analog (u);
        }
    }

    void process (float* left, float* right, int n) override
    {
        float* const side[2] = { left, right };
        for (int ch = 0; ch < 2; ++ch)
            for (int i = 0; i < n; ++i)
            {
                const double dry = side[ch][i];
                double y = shaped (drive * (blockDc ? second.tick (first.tick (dry, ch), ch) : dry));
                if (clip == Clip::soft)       y = analog (y);
                else if (clip == Clip::hard)  y = juce::jlimit (-1.0, 1.0, y);
                side[ch][i] = (float) ((1.0 - mix) * dry + mix * output * y);
            }
    }

    const Curve curve;
    const Clip clip;
    const double drive, output, mix;
    const bool blockDc;
    OnePoleHighPass first, second;
};

//==============================================================================
// A volume ducker triggered by a key, fitted to recordings of the GMaudio Ducker 1.6 (a Max for
// Live device) in Live 12.4 (2026-12-08) at its Curve 0, envelope mode and polarity as loaded.
// Each hit of the key, however loud (bursts from 0 to -30 dBFS and a single sample all act the
// same), fades the track to silence over the 10 ms before the hit, holds it there for `hold_ms`,
// and lets it back over `release_ms` along x - 0.05 sin(2 pi x). The gain is within 0.04 of
// Live's through one hit. With no key routed Live's device passes audio.
// What counts as a hit, from a probe key (2026-12-12): the key's peak level (instant up, falling
// with a 104 ms time constant, about 83 dB a second) rising more than -34 dBFS above its own
// 104 ms average, and no hit in the 86 ms before. So a first hit needs -34 dBFS, a hit soon after
// another must beat what is left of the last one, and a second equal hit is ignored until 86 ms
// have passed. On a saved set's own kick pattern (hits down to 105 ms apart, ringing into each
// other) and snare track this finds all 78 of Live's hits and no others. Not right yet on keys
// that are not hits: bursts of noise (Live fires again 140 to 170 ms in) and a held 60 Hz tone
// (Live fires once more, at its end; this fires a few times near its start).
struct Ducker : Dsp
{
    Ducker (double rate, const juce::var& p)
        : look ((int) std::lround (latencyOf ("ducker", p) * rate)),
          hold (juce::jmax (0.0, number (p, "hold_ms", 40.0)) * rate / 1000.0),
          release (juce::jmax (1.0, number (p, "release_ms", 125.0)) * rate / 1000.0),
          amount (juce::jlimit (0.0, 1.0, number (p, "amount", 1.0))),
          decay (std::exp (-1.0 / (0.104 * rate))),
          slow (1.0 - std::exp (-1.0 / (0.104 * rate))),
          lockout (0.086 * rate)
    {
        held[0].assign ((size_t) look + 1, 0.0f);
        held[1].assign ((size_t) look + 1, 0.0f);
    }

    // The gain `since` samples after a hit was heard at the input; the output runs `look` behind.
    double shape (double since) const
    {
        const double t = since - look;
        if (t < 0.0)              return -t / look;
        if (t < hold)             return 0.0;
        if (t >= hold + release)  return 1.0;
        const double x = (t - hold) / release;
        return x - 0.05 * std::sin (2.0 * pi * x);
    }

    void process (float* left, float* right, int n) override   { processKeyed (left, right, nullptr, nullptr, n); }

    void processKeyed (float* left, float* right, const float* keyLeft, const float* keyRight, int n) override
    {
        for (int i = 0; i < n; ++i)
        {
            const double key = keyLeft != nullptr ? juce::jmax (std::abs ((double) keyLeft[i]), std::abs ((double) keyRight[i])) : 0.0;
            level = juce::jmax (key, level * decay);
            average += slow * (level - average);
            const bool over = level - average > 0.02;         // -34 dBFS
            if (over && ! wasOver && since >= lockout)
            {
                before = since;                               // the hit before this one may still be letting go
                since = 0.0;
            }
            wasOver = over;
            const double gain = 1.0 - amount * (1.0 - juce::jmin (shape (since), shape (before)));
            since = juce::jmin (since + 1.0, 1.0e12);
            before = juce::jmin (before + 1.0, 1.0e12);

            held[0][at] = left[i];
            held[1][at] = right[i];
            at = at == (size_t) look ? 0 : at + 1;             // the oldest sample: `look` samples back
            left[i] = (float) (held[0][at] * gain);
            right[i] = (float) (held[1][at] * gain);
        }
    }

    const int look;
    const double hold, release, amount, decay, slow, lockout;
    double level = 0.0, average = 0.0, since = 1.0e12, before = 1.0e12;
    bool wasOver = false;
    std::vector<float> held[2];
    size_t at = 0;
};

//==============================================================================
// Plays one audio file from notes: the stand-in for Live's Simpler (one-shot and classic modes)
// and Drum Cell, read from recordings of both playing a note pattern.
//   file                the audio file (absolute path); start, end: the slice of it in frames (end 0 = all)
//   root, transpose     the note that plays it at its own speed, and semitones added to every note
//   gain_db             level; velocity_to_volume (0..1) adds 0.4 dB x it for each velocity step above 70
//   fade_in_ms          a straight fade in from each note's start
//   fade_out_ms         a fade over the end of the slice; fade_out_curve "linear" or "cosine"
//   hold_ms, decay_ms   Drum Cell's envelope: the level creeps from 0.915 to 1 over the hold, then
//                       falls by 1/e every tenth of the decay (hold 0 = no such envelope)
//   gate, release_ms    a note ends when its key is let go, dying away to -60 dB over the release
//   voices              how many notes sound at once; one more fades the oldest out over 1 ms and
//                       itself starts when that fade is done, 1 ms late (as Live's does)
struct Sampler : Dsp
{
    Sampler (double rate, const juce::var& p)
        : rate (rate), root (number (p, "root", 60.0)), transpose (number (p, "transpose", 0.0)),
          gainDb (number (p, "gain_db", 0.0)), velocityToVolume (juce::jlimit (0.0, 1.0, number (p, "velocity_to_volume", 0.0))),
          fadeIn (juce::jmax (0.0, number (p, "fade_in_ms", 0.0)) / 1000.0 * rate),
          fadeOut (juce::jmax (0.0, number (p, "fade_out_ms", 0.0)) / 1000.0 * rate),
          cosine (text (p, "fade_out_curve", "linear") == "cosine"),
          hold (juce::jmax (0.0, number (p, "hold_ms", 0.0)) / 1000.0 * rate),
          decay (juce::jmax (1.0, number (p, "decay_ms", 1000.0) / 10000.0 * rate)),
          gate (flag (p, "gate", false)),
          release (std::exp (-6.908 / juce::jmax (1.0, number (p, "release_ms", 50.0) / 1000.0 * rate))),
          most (juce::jlimit (1, maxVoices - 8, (int) number (p, "voices", 1.0)))
    {
        juce::AudioFormatManager formats;
        formats.registerBasicFormats();
        const juce::String path = text (p, "file", "");
        if (! juce::File::isAbsolutePath (path))
            return;
        if (auto reader = std::unique_ptr<juce::AudioFormatReader> (formats.createReaderFor (juce::File (path))))
        {
            const auto frames = (int) juce::jmin<juce::int64> (reader->lengthInSamples, 1 << 28);
            first = juce::jlimit (0, frames, (int) number (p, "start", 0.0));
            const int end = (int) number (p, "end", 0.0);
            last = end > first ? juce::jmin (end, frames) : frames;
            data.setSize (2, frames + 1);                    // one more, silent, so the last frame can be read between
            data.clear();
            reader->read (&data, 0, frames, 0, true, true);  // a mono file plays on both sides
            speed = reader->sampleRate / rate;
        }
    }

    bool loaded() const                                      { return data.getNumSamples() > 0; }
    bool instrument() const override                         { return true; }

    void noteOn (int pitch, int velocity) override
    {
        if (! loaded())
            return;
        int sounding = 0;
        Voice* oldest = nullptr;
        for (auto& v : voices)
            if (v.on && v.cut >= 1.0)
            {
                ++sounding;
                if (oldest == nullptr || v.age > oldest->age)
                    oldest = &v;
            }
        const bool cuts = sounding >= most && oldest != nullptr;
        if (cuts)
            oldest->cut = 1.0 - 1.0 / (cutTime * rate);      // one more than there are voices: the oldest goes
        Voice* free = nullptr;
        for (auto& v : voices)
            if (! v.on)                                      { free = &v; break; }
        if (free == nullptr)
            free = oldest != nullptr ? oldest : &voices[0];
        *free = {};
        free->on = true;
        free->wait = cuts ? std::round (cutTime * rate) : 0.0;
        free->pitch = pitch;
        free->speed = std::pow (2.0, (pitch - root + transpose) / 12.0);
        free->step = speed * free->speed;
        free->gain = gainOf (gainDb + 0.4 * velocityToVolume * (velocity - 70));
    }

    void noteOff (int pitch) override
    {
        if (gate)
            for (auto& v : voices)
                if (v.on && v.pitch == pitch)
                    v.released = true;
    }

    void allNotesOff() override
    {
        for (auto& v : voices)
            v.on = false;
    }

    void process (float* left, float* right, int n) override
    {
        const float* in[2] = { data.getReadPointer (0), data.getReadPointer (1) };
        for (auto& v : voices)
        {
            if (! v.on)
                continue;
            for (int i = 0; i < n; ++i)
            {
                if (v.wait >= 1.0)                                       { v.wait -= 1.0; continue; }
                const double at = first + v.position;
                const double left_ = ((double) last - at) / v.step;       // samples of output until the slice ends
                if (left_ <= 0.0 || v.level < 1.0e-5)                    { v.on = false; break; }
                double env = v.gain * v.level;
                if (v.age < fadeIn)
                    env *= v.age / fadeIn;
                if (left_ < fadeOut)
                    env *= cosine ? 0.5 - 0.5 * std::cos (pi * left_ / fadeOut) : left_ / fadeOut;
                if (hold > 0.0)                                           // this envelope runs at the note's own speed
                {
                    const double shape = v.age * v.speed < hold ? 0.915 + 0.085 * v.age * v.speed / hold : std::exp (-(v.age * v.speed - hold) / decay);
                    if (shape < 1.0e-4)                                  { v.on = false; break; }     // died away
                    env *= shape;
                }
                const int k = (int) at;
                const double f = at - k;
                left[i] += (float) (env * (in[0][k] + f * (in[0][k + 1] - in[0][k])));
                right[i] += (float) (env * (in[1][k] + f * (in[1][k + 1] - in[1][k])));
                v.position += v.step;
                v.age += 1.0;
                if (v.released)
                    v.level *= release;
                if (v.cut < 1.0)
                    v.level = juce::jmax (0.0, v.level - (1.0 - v.cut));
            }
        }
    }

private:
    struct Voice
    {
        bool on = false, released = false;
        int pitch = 0;
        double position = 0.0, step = 1.0, speed = 1.0, gain = 1.0, age = 0.0, level = 1.0, cut = 1.0, wait = 0.0;
    };

    static constexpr double cutTime = 0.001;                 // seconds

    static constexpr int maxVoices = 40;
    const double rate, root, transpose, gainDb, velocityToVolume, fadeIn, fadeOut;
    const bool cosine;
    const double hold, decay;
    const bool gate;
    const double release;
    const int most;
    juce::AudioBuffer<float> data;
    int first = 0, last = 0;
    double speed = 1.0;
    Voice voices[maxVoices];
};

// Whether a device makes its sound from notes instead of from audio coming in.
inline bool playsNotes (const juce::String& kind)   { return kind == "sampler"; }

//==============================================================================
inline std::unique_ptr<Dsp> make (const juce::String& kind, double rate, const juce::var& params)
{
    if (kind == "sampler")      return std::make_unique<Sampler> (rate, params);
    if (kind == "ducker")       return std::make_unique<Ducker> (rate, params);
    if (kind == "saturator")    return std::make_unique<Saturator> (rate, params);
    if (kind == "compressor")   return std::make_unique<Compressor> (rate, params);
    if (kind == "utility")      return std::make_unique<Utility> (rate, params);
    if (kind == "eq")           return std::make_unique<Eq> (rate, params);
    if (kind == "passthrough")  return std::make_unique<Passthrough>();
    return {};
}

// What is wrong with a device's params, or empty. Checked before a render starts.
inline juce::String problem (const juce::String& kind, const juce::var& params)
{
    const auto made = make (kind, 48000.0, params);
    if (made == nullptr)
        return "no built-in device called " + kind;
    if (kind == "eq")
        if (const auto bad = Eq (48000.0, params).unknown; bad.isNotEmpty())
            return "eq has no band type " + bad;
    if (kind == "saturator" && Saturator::curveOf (text (params, "type", "analog_clip")) == Saturator::Curve::unknown)
        return "saturator has no curve called " + text (params, "type", "");
    if (kind == "saturator" && Saturator::clipOf (text (params, "output_clip", "none")) == Saturator::Clip::unknown)
        return "saturator has no output clip called " + text (params, "output_clip", "");
    if (kind == "compressor")
        if (const auto bad = Compressor (48000.0, params).unknown; bad.isNotEmpty())
            return "compressor has no model or sidechain filter called " + bad;
    if (const auto* sampler = dynamic_cast<const Sampler*> (made.get()); sampler != nullptr && ! sampler->loaded())
        return "sampler cannot read the audio file " + text (params, "file", "(none given)");
    if (kind == "utility" && Utility::modeOf (params) == Utility::Mode::unknown)
        return "utility has no channel mode " + text (params, "channel_mode", "");
    return {};
}

//==============================================================================
// The Tracktion plugin that carries a Dsp. Its state holds "kind" and "params" (JSON text).
class NativeDevice : public te::Plugin
{
public:
    inline static const char* xmlTypeName = "native_device";
    static const char* getPluginName()                                   { return "Native device"; }

    NativeDevice (te::PluginCreationInfo info) : te::Plugin (info) {}
    ~NativeDevice() override                                             { notifyListenersOfDeletion(); }

    juce::String getName() const override                                { return state["kind"].toString(); }
    juce::String getPluginType() override                                { return xmlTypeName; }
    juce::String getSelectableDescription() override                     { return getName(); }
    BusLayout getBusses() const override                                 { return BusLayout::singlePassThrough(); }
    // An instrument is fed the track's notes and needs no audio coming in.
    bool instrument() const                                              { return playsNotes (state["kind"].toString()); }
    bool takesMidiInput() override                                       { return instrument(); }
    bool isSynth() override                                              { return instrument(); }
    bool producesAudioWhenNoAudioInput() override                        { return instrument(); }
    // A device with a key has two more inputs, which Tracktion fills from the key's track.
    bool keyed() const                                                   { return getSidechainSourceID().isValid() && takesKey (state["kind"].toString()); }
    void getChannelNames (juce::StringArray* ins, juce::StringArray* outs) override
    {
        if (ins != nullptr)   *ins = keyed() ? juce::StringArray { "L", "R", "Key L", "Key R" } : juce::StringArray { "L", "R" };
        if (outs != nullptr)  *outs = { "L", "R" };
    }
    double getLatencySeconds() override
    {
        return latencyOf (state["kind"].toString(), juce::JSON::parse (state["params"].toString()));
    }

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        dsp = make (state["kind"].toString(), info.sampleRate, juce::JSON::parse (state["params"].toString()));
        scratch.resize ((size_t) juce::jmax (1, info.blockSizeSamples));        // no allocation while playing
        rate = info.sampleRate;
    }

    void deinitialise() override {}

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (dsp == nullptr || fc.destBuffer == nullptr || ! isEnabled())
            return;
        auto& buffer = *fc.destBuffer;
        const int n = fc.bufferNumSamples;
        float* left = buffer.getWritePointer (0, fc.bufferStartSample);
        if (dsp->instrument())
        {
            if ((size_t) n > scratch.size())
                scratch.resize ((size_t) n);
            float* right = buffer.getNumChannels() > 1 ? buffer.getWritePointer (1, fc.bufferStartSample) : scratch.data();
            std::fill (left, left + n, 0.0f);
            std::fill (right, right + n, 0.0f);
            int done = 0;                                     // each note takes effect at its own sample of the block
            if (auto* notes = fc.bufferForMidiMessages)
            {
                if (notes->isAllNotesOff)
                    dsp->allNotesOff();
                for (auto& m : *notes)
                {
                    // a note between two samples starts on the later one, as Live's does
                    const int at = juce::jlimit (done, n, (int) std::ceil (m.getTimeStamp() * rate - 1.0e-4));
                    dsp->process (left + done, right + done, at - done);
                    done = at;
                    if (m.isNoteOn())        dsp->noteOn (m.getNoteNumber(), m.getVelocity());
                    else if (m.isNoteOff())  dsp->noteOff (m.getNoteNumber());
                }
            }
            return dsp->process (left + done, right + done, n - done);
        }
        if (buffer.getNumChannels() > 3 && keyed())
            return dsp->processKeyed (left, buffer.getWritePointer (1, fc.bufferStartSample), buffer.getReadPointer (2, fc.bufferStartSample),
                                      buffer.getReadPointer (3, fc.bufferStartSample), n);
        if (buffer.getNumChannels() > 1)
            return dsp->process (left, buffer.getWritePointer (1, fc.bufferStartSample), n);
        if ((size_t) n > scratch.size())
            scratch.resize ((size_t) n);
        std::copy (left, left + n, scratch.begin());         // a mono buffer: both sides are the one channel
        dsp->process (left, scratch.data(), n);
    }

private:
    std::unique_ptr<Dsp> dsp;
    std::vector<float> scratch;
    double rate = 48000.0;

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (NativeDevice)
};

} // namespace native
