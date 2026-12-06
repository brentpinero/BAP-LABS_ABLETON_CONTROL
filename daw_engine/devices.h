/*
    devices.h — the engine's own devices: effects that run inside the engine, with no plugin
    behind them. They exist so that sets using a DAW's stock devices sound right in the sandbox.

      Dsp            one effect: built from {name: value} in real units, processes stereo in place
      NativeDevice   the one Tracktion plugin type that carries any of them (state: kind, params)
      make, problem  a device by the name of its kind; what is wrong with a kind or its params

    Kinds:
      passthrough    leaves the audio alone (analysers, meters)
      utility        channel mode, polarity, width, mono, bass mono, balance, gain, DC filter, mute
      eq             up to any number of bands (cuts, shelves, bell, notch), output gain, gain scale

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
};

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
inline std::unique_ptr<Dsp> make (const juce::String& kind, double rate, const juce::var& params)
{
    if (kind == "utility")      return std::make_unique<Utility> (rate, params);
    if (kind == "eq")           return std::make_unique<Eq> (rate, params);
    if (kind == "passthrough")  return std::make_unique<Passthrough>();
    return {};
}

// What is wrong with a device's params, or empty. Checked before a render starts.
inline juce::String problem (const juce::String& kind, const juce::var& params)
{
    if (make (kind, 48000.0, params) == nullptr)
        return "no built-in device called " + kind;
    if (kind == "eq")
        if (const auto bad = Eq (48000.0, params).unknown; bad.isNotEmpty())
            return "eq has no band type " + bad;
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

    void initialise (const te::PluginInitialisationInfo& info) override
    {
        dsp = make (state["kind"].toString(), info.sampleRate, juce::JSON::parse (state["params"].toString()));
        scratch.resize ((size_t) juce::jmax (1, info.blockSizeSamples));        // no allocation while playing
    }

    void deinitialise() override {}

    void applyToBuffer (const te::PluginRenderContext& fc) override
    {
        if (dsp == nullptr || fc.destBuffer == nullptr || ! isEnabled())
            return;
        auto& buffer = *fc.destBuffer;
        const int n = fc.bufferNumSamples;
        float* left = buffer.getWritePointer (0, fc.bufferStartSample);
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

    JUCE_DECLARE_NON_COPYABLE_WITH_LEAK_DETECTOR (NativeDevice)
};

} // namespace native
