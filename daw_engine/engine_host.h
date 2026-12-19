/*
    engine_host.h — what the engine needs to host plugins out of process inside Tracktion:

      PlughostInstance   a JUCE plugin instance whose processing runs in a plughost helper
      PlughostFormat     the JUCE plugin format ("Plughost") that creates them from an id
      BridgeBehaviour    resolves those ids for Tracktion (never by name)
      HeadlessUI         lets Tracktion render without a GUI
      buildProjectTracks builds an edit from a compiled native project (daw_project/render.py)

    The engine's own devices (no plugin behind them) are in devices.h.

    Included by daw_engine.cpp (the engine) and by the bridge benchmark
    (daw_bench/plughost_bridge/bridge_probe). The C ABI it wraps is
    daw_bench/plughost_bridge/plughost_bridge.h (Rust, libplughost_bridge.a).
*/
#pragma once

#include <JuceHeader.h>
#include "../daw_bench/plughost_bridge/plughost_bridge.h"
#include <atomic>
#include <chrono>
#include <iostream>
#include <map>
#include <mutex>
#include <thread>

namespace te = tracktion;
using Clock = std::chrono::steady_clock;

#include "devices.h"

//==============================================================================
// A JUCE plugin instance whose processing runs in a plughost helper process.
class PlughostInstance : public juce::AudioPluginInstance
{
public:
    PlughostInstance (juce::String spec, juce::String helper, ph_bridge* b, juce::var info,
                      double sr, int block)
        : juce::AudioPluginInstance (busesFor (info)), spec (std::move (spec)), helper (std::move (helper)),
          bridge (b), info (std::move (info)), openRate (sr), openBlock (block)
    {
        events.reserve (4096);
        changes.reserve (1024);
        pieceChanges.reserve (1024);
        pieceEvents.reserve (4096);
        setLatencySamples ((int) this->info["latency"]);
        instances().add (this);
    }

    ~PlughostInstance() override
    {
        if (recoveryThread.joinable()) recoveryThread.join();
        instances().removeFirstMatchingValue (this);
        closeRt();
        ph_close (bridge);
    }

    static juce::Array<PlughostInstance*>& instances() { static juce::Array<PlughostInstance*> a; return a; }

    static BusesProperties busesFor (const juce::var& info)
    {
        BusesProperties b;
        const int outs = (int) info["outputs"], ins = (int) info["inputs"];
        if (ins > 0) b = b.withInput ("Input", juce::AudioChannelSet::canonicalChannelSet (ins), true);
        return b.withOutput ("Output", juce::AudioChannelSet::canonicalChannelSet (juce::jmax (1, outs)), true);
    }

    //==============================================================================
    const juce::String getName() const override             { return info["name"].toString(); }
    bool acceptsMidi() const override                        { return (bool) info["instrument"]; }
    bool producesMidi() const override                       { return false; }
    double getTailLengthSeconds() const override             { return 0.0; }
    bool hasEditor() const override                          { return false; }
    juce::AudioProcessorEditor* createEditor() override      { return nullptr; }
    int getNumPrograms() override                            { return 1; }
    int getCurrentProgram() override                         { return 0; }
    void setCurrentProgram (int) override                    {}
    const juce::String getProgramName (int) override         { return {}; }
    void changeProgramName (int, const juce::String&) override {}
    // State = every chain slot's native preset, fetched from / pushed to the helper. State and
    // parameter calls come from the message thread and take bridgeLock without waiting: while
    // a crashed helper is being recovered (which holds it) they are refused, not queued.
    void getStateInformation (juce::MemoryBlock& dest) override
    {
        const std::unique_lock<std::mutex> lock (bridgeLock, std::try_to_lock);
        size_t n = 0;
        if (const auto* data = lock ? ph_state_save (bridge, &n) : nullptr)
            dest.append (data, n);
        else
            ++stateErrors;
    }

    void setStateInformation (const void* data, int size) override
    {
        const std::unique_lock<std::mutex> lock (bridgeLock, std::try_to_lock);
        if (! lock || ph_state_load (bridge, static_cast<const uint8_t*> (data), (size_t) size) != 0)
        {
            std::cerr << "state load (" << size << " bytes): " << (lock ? ph_last_error (bridge) : "recovering") << "\n";
            ++stateErrors;
            return;
        }
        ++stateLoads;
        if (rt != nullptr)
            ph_snapshot (bridge);   // a later crash recovery restores this state, not the old one
    }

    // The parameters of one chain slot: [{"id","title","units","value","default","steps"}].
    juce::var parameters (int slot)
    {
        const std::unique_lock<std::mutex> lock (bridgeLock, std::try_to_lock);
        size_t n = 0;
        if (const auto* json = lock ? ph_parameters_json (bridge, (uint32_t) slot, &n) : nullptr)
            return juce::JSON::parse (juce::String::fromUTF8 ((const char*) json, (int) n));
        std::cerr << "parameters: " << (lock ? ph_last_error (bridge) : "recovering") << "\n";
        return {};
    }

    // The id of the first parameter in `list` (this slot's parameters()) whose title, or
    // "#<id>", is `key`; -1 if there is none.
    static juce::int64 parameterId (const juce::var& list, const juce::String& key)
    {
        if (auto* params = list.getArray())
            for (auto& p : *params)
                if (p["title"].toString() == key || "#" + p["id"].toString() == key)
                    return (juce::int64) p["id"];
        return -1;
    }

    // Automates one parameter: `points` are (seconds, value 0..1) in time order. Before playback.
    void automate (int slot, juce::int64 id, std::vector<std::pair<double, double>> points)
    {
        if (! points.empty())
            curves.push_back ({ slot, id, std::move (points), -1.0 });
    }

    // Sets the first parameter in `list` (this slot's parameters()) whose title, or "#<id>",
    // is `key` (value 0..1).
    bool setParameter (int slot, const juce::var& list, const juce::String& key, double value)
    {
        const std::unique_lock<std::mutex> lock (bridgeLock, std::try_to_lock);
        if (auto* params = lock ? list.getArray() : nullptr)
            for (auto& p : *params)
                if (p["title"].toString() == key || "#" + p["id"].toString() == key)
                {
                    if (ph_set_parameter (bridge, (uint32_t) slot, (uint64_t) (juce::int64) p["id"], value) == 0)
                        return true;
                    std::cerr << "set parameter: " << ph_last_error (bridge) << "\n";
                    return false;
                }
        return false;
    }

    void fillInPluginDescription (juce::PluginDescription& d) const override
    {
        d.name = d.descriptiveName = getName();
        d.pluginFormatName = "Plughost";
        d.fileOrIdentifier = spec;
        d.manufacturerName = info["vendor"].toString();
        d.isInstrument = (bool) info["instrument"];
        d.uniqueId = d.deprecatedUid = spec.hashCode();
        d.numInputChannels = (int) info["inputs"];
        d.numOutputChannels = (int) info["outputs"];
    }

    // Tracktion's Renderer calls this AFTER prepareToPlay, so an offline render arrives with the
    // realtime endpoint already running (plughost refuses blocking processing while it runs), and
    // with delay compensation already built from the realtime latency, which Tracktion does not
    // re-read. So: stop the endpoint here, and keep ONE latency for both paths: the offline path
    // delays its output by the endpoint's extra latency (latency_quanta * quantum).
    void setNonRealtime (bool offline) noexcept override
    {
        juce::AudioPluginInstance::setNonRealtime (offline);
        if (offline)
            closeRt();
    }

    //==============================================================================
    void prepareToPlay (double sr, int block) override
    {
        resendAutomation = true;    // the plugin may be a fresh one: it has none of the values sent so far
        closeRt();
        if (sr != openRate || block > openBlock)
            reopen (sr, block);

        // One latency for both paths: the chain's plus the endpoint's extra quanta.
        quantum = block;
        extra = latencyQuanta * quantum;
        delay.setSize (2, extra + 8192);
        delay.clear();
        delayPos = 0;
        setLatencySamples ((int) info["latency"] + extra);
        if (isNonRealtime())
            return;
        // Realtime: one endpoint call per quantum = the engine's block size.
        rt = ph_rt_open (bridge, (uint32_t) quantum, latencyQuanta);
        uint32_t total = 0;
        if (rt == nullptr || ph_rt_start (bridge, &total) != 0)
            DBG ("plughost realtime start failed: " << ph_last_error (bridge));
        jassert ((int) total == getLatencySamples());
        ph_snapshot (bridge);
    }

    void releaseResources() override { closeRt(); }

    void processBlock (juce::AudioBuffer<float>& buffer, juce::MidiBuffer& midi) override
    {
        const int n = buffer.getNumSamples();
        events.clear();
        for (const auto m : midi)
            if (m.numBytes <= 3 && events.size() < events.capacity())
                events.push_back ({ (uint32_t) m.samplePosition, m.data[0],
                                    m.numBytes > 1 ? m.data[1] : (uint8_t) 0,
                                    m.numBytes > 2 ? m.data[2] : (uint8_t) 0, 0 });

        ph_transport t { 0.0, 0, 0 };
        if (auto* ph = getPlayHead())
            if (auto pos = ph->getPosition())
            {
                t.tempo = pos->getBpm().orFallback (0.0);
                t.sample_position = pos->getTimeInSamples().orFallback (0);
                t.playing = pos->getIsPlaying() ? 1 : 0;
            }

        // Parameter automation: each curve evaluated every `automationStep` samples of the
        // block, and sent only where its value moves.
        // The playhead position a plugin is given trails the audio it is processing by the
        // latency the plugin reports (measured: a change landed exactly that late), so the
        // curves are read that far ahead.
        changes.clear();
        if (resendAutomation.exchange (false))
            for (auto& curve : curves)
                curve.sent = -1.0;
        const auto audioPosition = t.sample_position + getLatencySamples();
        for (auto& curve : curves)
            for (int offset = 0; offset < n && changes.size() < changes.capacity(); offset += automationStep)
                if (const double value = curve.at ((double) (audioPosition + offset) / openRate); value != curve.sent)
                    changes.push_back ({ (uint32_t) curve.slot, (uint32_t) offset, (uint64_t) curve.id, curve.sent = value });

        const int ins = (int) info["inputs"], outs = (int) info["outputs"];
        const float* in[2] = { buffer.getReadPointer (0), buffer.getReadPointer (juce::jmin (1, buffer.getNumChannels() - 1)) };
        float* out[2] = { scratch.getWritePointer (0), scratch.getWritePointer (1) };
        scratch.setSize (2, n, false, false, true);
        out[0] = scratch.getWritePointer (0);
        out[1] = scratch.getWritePointer (1);

        int r;
        if (isNonRealtime() || rt == nullptr)
        {
            if (curves.empty())
            {
                r = ph_process (bridge, ins > 0 ? in : nullptr, out, (uint32_t) n, events.data(), (uint32_t) events.size(), t, nullptr, 0);
            }
            else
            {
                // Many plugins apply a parameter change only at the next block boundary, so an
                // automated chain is processed in pieces of automationStep: each change then
                // lands at the start of its own piece.
                r = 0;
                for (int start = 0; start < n && r == 0; start += automationStep)
                {
                    const int length = juce::jmin (automationStep, n - start);
                    pieceEvents.clear();
                    for (auto& e : events)
                        if ((int) e.offset >= start && (int) e.offset < start + length)
                            pieceEvents.push_back ({ e.offset - (uint32_t) start, e.status, e.data1, e.data2, 0 });
                    pieceChanges.clear();
                    for (auto& c : changes)
                        if ((int) c.offset == start)
                            pieceChanges.push_back ({ c.slot, 0, c.id, c.value });
                    const float* pieceIn[2] = { in[0] + start, in[1] + start };
                    float* pieceOut[2] = { out[0] + start, out[1] + start };
                    auto pieceTransport = t;
                    pieceTransport.sample_position += start;
                    r = ph_process (bridge, ins > 0 ? pieceIn : nullptr, pieceOut, (uint32_t) length,
                                    pieceEvents.data(), (uint32_t) pieceEvents.size(), pieceTransport,
                                    pieceChanges.data(), (uint32_t) pieceChanges.size());
                }
            }
            delayBy (n);   // match the realtime path's latency
        }
        else
        {
            r = (n == quantum) ? ph_rt_process (rt, ins > 0 ? in : nullptr, out, (uint32_t) n,
                                                events.data(), (uint32_t) events.size(), t,
                                                changes.data(), (uint32_t) changes.size())
                               : -2;   // a block of another size: plughost would resync
            if (r == 1) fallbacks.fetch_add (1);
            if (r == -2) { sizeMismatches.fetch_add (1); scratch.clear(); }
        }
        if (r < 0 && r != -2) { errors.fetch_add (1); scratch.clear(); }

        for (int c = 0; c < buffer.getNumChannels(); ++c)
            buffer.copyFrom (c, 0, scratch, juce::jmin (c, outs - 1), 0, n);
    }

    //==============================================================================
    // Control thread: recover the realtime chain from the snapshot after a crash or hang.
    juce::var pollAndRecover (double hangMs)
    {
        char buf[1024];
        ph_rt_status_json (bridge, buf, sizeof (buf));
        auto st = juce::JSON::parse (juce::String (buf));
        if (((bool) st["helper_exited"] || (double) st["stalled_ms"] > hangMs)
            && recoveries.size() < 3 && ! recovering.exchange (true))
        {
            if (recoveries.isEmpty())
            {
                errorsAtExit = errors.load();
                statusAtExit = st;
                hadRt = rt != nullptr;
            }
            // Each chain recovers on its own thread, so several crashed tracks come back together.
            if (recoveryThread.joinable()) recoveryThread.join();
            recoveryThread = std::thread ([this]
            {
                double ms = -1;
                const std::lock_guard<std::mutex> bridgeInUse (bridgeLock);
                const int r = ph_recover_rt (bridge, &ms);
                resendAutomation = true;                    // the recovered plugin is at its snapshot's values
                const juce::ScopedLock sl (recoveryLock);
                recoveries.add (juce::var (r == 0 ? ms : -1.0));
                if (r != 0)
                    recoveryErrors.add (juce::String (juce::CharPointer_UTF8 (ph_last_error (bridge))));
                recovering = false;
            });
        }
        return st;
    }

    // Called once when warm-up ends: later reports give missed/late since then.
    void markWarm()
    {
        char buf[1024];
        ph_rt_status_json (bridge, buf, sizeof (buf));
        warm = juce::JSON::parse (juce::String (buf));
        errorsAtWarm = errors.load();
    }

    juce::var report()
    {
        if (recoveryThread.joinable()) recoveryThread.join();
        const juce::ScopedLock sl (recoveryLock);
        char buf[1024];
        ph_rt_status_json (bridge, buf, sizeof (buf));
        auto* o = new juce::DynamicObject();
        auto st = juce::JSON::parse (juce::String (buf));
        o->setProperty ("status", st);
        if (warm.isObject())
        {
            o->setProperty ("missed_after_warmup", (int) st["missed"] - (int) warm["missed"]);
            o->setProperty ("late_after_warmup", (int) st["late"] - (int) warm["late"]);
        }
        o->setProperty ("fallbacks", (int) fallbacks.load());
        o->setProperty ("size_mismatches", (int) sizeMismatches.load());
        o->setProperty ("errors", (int) errors.load());
        o->setProperty ("state_loads", stateLoads);
        o->setProperty ("state_errors", stateErrors);
        o->setProperty ("latency", getLatencySamples());
        o->setProperty ("recoveries_ms", recoveries);
        o->setProperty ("recovery_errors", recoveryErrors);
        o->setProperty ("errors_at_warm", errorsAtWarm);
        o->setProperty ("errors_at_exit", errorsAtExit);
        o->setProperty ("status_at_exit", statusAtExit);
        o->setProperty ("had_rt_at_exit", hadRt);
        return o;
    }

    static int latencyQuanta;

private:
    // Delays scratch[0..n) by `extra` samples through a circular buffer.
    void delayBy (int n)
    {
        if (extra <= 0) return;
        const int size = delay.getNumSamples();
        for (int c = 0; c < 2; ++c)
        {
            auto* d = delay.getWritePointer (c);
            auto* x = scratch.getWritePointer (c);
            for (int i = 0; i < n; ++i)
            {
                const int w = (delayPos + i) % size;
                const int r = (w - extra + size) % size;
                d[w] = x[i];
                x[i] = d[r];
            }
        }
        delayPos = (delayPos + n) % size;
    }

    void closeRt()
    {
        if (rt != nullptr) { ph_rt_stop (bridge); ph_rt_close (rt); rt = nullptr; }
    }

    void reopen (double sr, int block)
    {
        auto job = juce::JSON::parse (spec.fromFirstOccurrenceOf ("plughost:", false, false));
        job.getDynamicObject()->setProperty ("sr", sr);
        job.getDynamicObject()->setProperty ("block", block);
        char err[1024] = {};
        const std::lock_guard<std::mutex> lock (bridgeLock);
        if (auto* b = ph_open (helper.toRawUTF8(), juce::JSON::toString (job, true).toRawUTF8(), err, sizeof (err)))
        {
            // The new helper starts from the spec: carry the live state over
            size_t n = 0;
            if (const auto* state = ph_state_save (bridge, &n); state == nullptr || ph_state_load (b, state, n) != 0)
                ++stateErrors;
            ph_close (bridge);
            bridge = b;
            openRate = sr;
            openBlock = block;
            char buf[1024];
            ph_info_json (bridge, buf, sizeof (buf));
            info = juce::JSON::parse (juce::String (buf));
        }
        else
            DBG ("plughost reopen failed: " << err);
    }

    juce::String spec, helper;
    ph_bridge* bridge = nullptr;
    ph_rt* rt = nullptr;
    juce::var info;
    double openRate = 0;
    int openBlock = 0, quantum = 0, extra = 0, delayPos = 0;
    juce::AudioBuffer<float> delay { 2, 8192 };
    std::vector<ph_midi> events;

    // One automated plugin parameter: straight lines between (seconds, value) points, held
    // before the first and after the last.
    struct Curve
    {
        int slot = 0;
        juce::int64 id = 0;
        std::vector<std::pair<double, double>> points;
        double sent = -1.0;     // the value last sent to the plugin

        double at (double seconds) const
        {
            if (seconds <= points.front().first) return points.front().second;
            if (seconds >= points.back().first)  return points.back().second;
            const auto next = std::upper_bound (points.begin(), points.end(), seconds,
                                                [] (double s, const auto& p) { return s < p.first; });
            const auto& a = *(next - 1);
            return a.second + (next->second - a.second) * (seconds - a.first) / (next->first - a.first);
        }
    };
    static constexpr int automationStep = 64;
    std::vector<Curve> curves;      // set before playback; read on the audio thread
    std::atomic<bool> resendAutomation { true };   // set when the plugin was (re)started: send every curve's value again
    std::vector<ph_param> changes, pieceChanges;
    std::vector<ph_midi> pieceEvents;
    juce::AudioBuffer<float> scratch { 2, 4096 };
    std::atomic<int> fallbacks { 0 }, sizeMismatches { 0 }, errors { 0 };
    juce::Array<juce::var> recoveries;
    juce::StringArray recoveryErrors;
    std::atomic<bool> recovering { false };
    std::thread recoveryThread;
    juce::CriticalSection recoveryLock;
    std::mutex bridgeLock;   // state, parameter and recovery calls on `bridge`, one at a time
    juce::var warm, statusAtExit;
    int errorsAtWarm = -1, errorsAtExit = -1;
    int stateLoads = 0, stateErrors = 0;
    bool hadRt = false;
};

inline int PlughostInstance::latencyQuanta = 1;

//==============================================================================
// fileOrIdentifier = "plughost:" + JSON job for ph_open (without sr/block).
class PlughostFormat : public juce::AudioPluginFormat
{
public:
    explicit PlughostFormat (juce::String helperPath) : helper (std::move (helperPath)) {}

    juce::String getName() const override { return "Plughost"; }

    // A "plughost:{...}" id fully describes its plugin: nothing is scanned or spawned.
    static juce::PluginDescription describe (const juce::String& id)
    {
        juce::PluginDescription d;
        d.pluginFormatName = "Plughost";
        d.fileOrIdentifier = id;
        d.name = nameFromId (id);
        d.uniqueId = d.deprecatedUid = id.hashCode();
        return d;
    }

    // The id of a serial chain of plugins ([{"bundle", "class_name"?, ...}]) in ONE helper.
    static juce::String chainId (const juce::var& slots, bool realtime)
    {
        auto* spec = new juce::DynamicObject();
        const juce::var specVar (spec);
        spec->setProperty ("realtime", realtime);
        spec->setProperty ("slots", slots);
        spec->setProperty ("class_name", "chain");
        return "plughost:" + juce::JSON::toString (specVar, true);
    }

    static juce::String nameFromId (const juce::String& id)
    {
        return juce::JSON::parse (id.fromFirstOccurrenceOf ("plughost:", false, false))["class_name"].toString();
    }

    void findAllTypesForFile (juce::OwnedArray<juce::PluginDescription>& results, const juce::String& id) override
    {
        if (fileMightContainThisPluginType (id))
            results.add (new juce::PluginDescription (describe (id)));
    }

    bool fileMightContainThisPluginType (const juce::String& id) override { return id.startsWith ("plughost:"); }
    juce::String getNameOfPluginFromIdentifier (const juce::String& id) override
    {
        return nameFromId (id);
    }
    bool pluginNeedsRescanning (const juce::PluginDescription&) override { return false; }
    bool doesPluginStillExist (const juce::PluginDescription&) override  { return true; }
    bool canScanForPlugins() const override                              { return false; }
    bool isTrivialToScan() const override                                { return true; }
    juce::StringArray searchPathsForPlugins (const juce::FileSearchPath&, bool, bool) override { return {}; }
    juce::FileSearchPath getDefaultLocationsToSearch() override         { return {}; }
    bool requiresUnblockedMessageThreadDuringCreation (const juce::PluginDescription&) const override { return false; }

    static std::string openJob (const juce::String& id, double sr, int block)
    {
        auto job = juce::JSON::parse (id.fromFirstOccurrenceOf ("plughost:", false, false));
        job.getDynamicObject()->setProperty ("sr", sr);
        job.getDynamicObject()->setProperty ("block", juce::jmax (block, 4096));   // room for any block size
        return juce::JSON::toString (job, true).toStdString();
    }

    // Starts `count` helpers for plugin `id` up front, `parallel` at a time, as an engine would
    // when it loads a set: createPluginInstance then takes a running one from the pool.
    void prespawn (const juce::String& id, double sr, int block, int count, int parallel)
    {
        const auto job = openJob (id, sr, block);
        const auto helperPath = helper.toStdString();
        std::atomic<int> next { 0 };
        std::vector<std::thread> threads;
        for (int t = 0; t < juce::jmax (1, parallel); ++t)
            threads.emplace_back ([&]
            {
                while (next.fetch_add (1) < count)
                {
                    char err[1024] = {};
                    auto* b = ph_open (helperPath.c_str(), job.c_str(), err, sizeof (err));
                    const std::lock_guard<std::mutex> lock (poolLock);
                    if (b != nullptr) pool[job].push_back (b);
                    else prespawnErrors.add (juce::String (juce::CharPointer_UTF8 (err)));
                }
            });
        for (auto& t : threads) t.join();
    }

    juce::StringArray prespawnErrors;

    void createPluginInstance (const juce::PluginDescription& d, double sr, int block,
                               PluginCreationCallback callback) override
    {
        const auto job = openJob (d.fileOrIdentifier, sr, block);
        ph_bridge* b = nullptr;
        {
            const std::lock_guard<std::mutex> lock (poolLock);
            if (auto& ready = pool[job]; ! ready.empty()) { b = ready.back(); ready.pop_back(); }
        }
        char err[1024] = {};
        if (b == nullptr)
            b = ph_open (helper.toRawUTF8(), job.c_str(), err, sizeof (err));
        if (b == nullptr) { callback (nullptr, "plughost: " + juce::String (juce::CharPointer_UTF8 (err))); return; }
        char buf[1024];
        ph_info_json (b, buf, sizeof (buf));
        callback (std::make_unique<PlughostInstance> (d.fileOrIdentifier, helper, b,
                                                      juce::JSON::parse (juce::String (buf)), sr, juce::jmax (block, 4096)),
                  {});
    }

private:
    juce::String helper;
    std::mutex poolLock;
    std::map<std::string, std::vector<ph_bridge*>> pool;
};

//==============================================================================
struct HeadlessUI : public te::UIBehaviour
{
    void runTaskWithProgressBar (te::ThreadPoolJobWithProgress& task) override
    {
        while (task.runJob() == juce::ThreadPoolJob::jobNeedsRunningAgain) {}
    }
    void showWarningMessage (const juce::String& m) override { std::cerr << "warning: " << m << "\n"; }
};

// Bridged plugins are resolved from their id alone, never from the known-plugin list.
// Without this hook Tracktion falls back to matching by NAME (every chain is called
// "chain"), and a saved edit can come back with a different chain from the persisted list.
struct BridgeBehaviour : public te::EngineBehaviour
{
    std::unique_ptr<juce::PluginDescription> findDescriptionForFileOrID (const juce::String& id) override
    {
        if (id.startsWith ("plughost:"))
            return std::make_unique<juce::PluginDescription> (PlughostFormat::describe (id));
        return {};
    }
};

// Adds a chain of plugins as ONE bridged plugin (one helper) at `index` of a plugin list, and
// applies each slot's "params": {title or "#id": value 0..1} on top of its preset.
static bool addBridgedChain (te::Edit& edit, te::PluginList& list, const juce::var& slots, int index,
                             const juce::String& where, bool realtime)
{
    auto* chain = slots.getArray();
    if (chain == nullptr || chain->isEmpty())
        return true;
    auto plugin = edit.getPluginCache().createNewPlugin (te::ExternalPlugin::xmlTypeName,
                                                         PlughostFormat::describe (PlughostFormat::chainId (slots, realtime)));
    list.insertPlugin (plugin, index, nullptr);
    auto* ext = dynamic_cast<te::ExternalPlugin*> (plugin.get());
    auto* inst = ext != nullptr ? dynamic_cast<PlughostInstance*> (ext->getAudioPluginInstance()) : nullptr;
    if (inst == nullptr)
        return std::cerr << where << ": devices failed to load: " << (ext ? ext->getLoadError() : juce::String()) << "\n", false;

    for (int slot = 0; slot < chain->size(); ++slot)
    {
        const auto& spec = chain->getReference (slot);
        auto* wanted = spec["params"].getDynamicObject();
        auto* automated = spec["automation"].getDynamicObject();     // {title or "#id": [[beat, value 0..1]]}
        if (wanted == nullptr && automated == nullptr)
            continue;
        const auto params = inst->parameters (slot);
        if (wanted != nullptr)
            for (auto& w : wanted->getProperties())
                if (! inst->setParameter (slot, params, w.name.toString(), (double) w.value))
                    return std::cerr << where << " device " << slot << ": no parameter " << w.name.toString() << "\n", false;
        if (automated != nullptr)
            for (auto& a : automated->getProperties())
            {
                const auto id = PlughostInstance::parameterId (params, a.name.toString());
                if (id < 0)
                    return std::cerr << where << " device " << slot << ": no parameter " << a.name.toString() << "\n", false;
                std::vector<std::pair<double, double>> points;
                if (auto* list = a.value.getArray())
                    for (auto& p : *list)
                        points.push_back ({ edit.tempoSequence.toTime (te::BeatPosition::fromBeats ((double) p[0])).inSeconds(), (double) p[1] });
                inst->automate (slot, id, std::move (points));
            }
    }
    return true;
}

// Adds a device chain at `index` of a plugin list. A slot {"native": kind, "params"} is one of
// the engine's own devices (devices.h) and becomes a plugin of its own; every run of hosted
// plugins between them becomes one bridged plugin. A native slot's "sidechain" is the index (in
// `tracks`) of the audio track whose output keys it: Tracktion taps that track after its fader.
static bool addChain (te::Edit& edit, te::PluginList& list, const juce::var& slots, int index,
                      const juce::String& where, bool realtime, const juce::Array<te::Track*>& tracks = {})
{
    auto* chain = slots.getArray();
    if (chain == nullptr)
        return true;
    juce::Array<juce::var> hosted;
    auto flush = [&]
    {
        if (hosted.isEmpty())
            return true;
        const bool ok = addBridgedChain (edit, list, juce::var (hosted), index, where, realtime);
        index += index >= 0 ? 1 : 0;
        hosted.clear();
        return ok;
    };
    for (auto& slot : *chain)
    {
        if (! slot.hasProperty ("native"))
        {
            hosted.add (slot);
            continue;
        }
        if (! flush())
            return false;
        const auto kind = slot["native"].toString();
        if (const auto wrong = native::problem (kind, slot["params"]); wrong.isNotEmpty())
            return std::cerr << where << ": " << wrong << "\n", false;
        auto plugin = edit.getPluginCache().createNewPlugin (native::NativeDevice::xmlTypeName, {});
        if (plugin == nullptr)
            return std::cerr << where << ": this engine has no built-in devices\n", false;
        plugin->state.setProperty ("kind", kind, nullptr);
        plugin->state.setProperty ("params", juce::JSON::toString (slot["params"], true), nullptr);
        list.insertPlugin (plugin, index, nullptr);
        index += index >= 0 ? 1 : 0;
        if (slot.hasProperty ("sidechain"))
        {
            const int from = slot["sidechain"];
            auto* source = dynamic_cast<te::AudioTrack*> (tracks[from]);        // nullptr out of range: juce::Array returns a default
            if (source == nullptr || ! native::takesKey (kind))
                return std::cerr << where << ": " << kind << " cannot be keyed from track " << from
                                 << " (the key must be an audio or return track, and the device one that takes a key)\n", false;
            plugin->setSidechainSourceID (source->itemID);
            plugin->guessSidechainRouting();                // inputs 3 and 4 from the key's track
        }
    }
    return flush();
}

// Writes automation points [[beat, value]] into a Tracktion parameter's curve, each value
// through `toParameter` (a volume in dB becomes a fader position).
template <typename ToParameter>
static void addAutomation (te::Edit& edit, te::AutomatableParameter& parameter, const juce::var& points, ToParameter&& toParameter)
{
    if (auto* list = points.getArray())
        for (auto& p : *list)
            parameter.getCurve().addPoint (edit.tempoSequence.toTime (te::BeatPosition::fromBeats ((double) p[0])),
                                           (float) toParameter ((double) p[1]), 0.0f, nullptr);
}

// Builds the edit's tracks from a compiled native project (daw_project/render.py):
//   [{"kind": "audio" | "group" | "return", "parent": index of its group or -1,
//     "volume_db", "makeup_db"?, "pan", "mute", "prefader"?, "automation"?: {"volume_db", "pan": [[beat, value]]},
//     "sends": [{"to": index of a return, "level_db", "automation"?: [[beat, dB]]}],
//     "chain": [{"bundle", "class_name"?, "preset"?, "params"?, "automation"?: {title or "#id": [[beat, 0..1]]}}
//               | {"native": kind, "params": {name: value in real units}, "sidechain"?: index of the track that keys it}],
//     "clips": [{"type": "midi", "start", "length", "notes": [[pitch, start, length, velocity]]}
//               | {"type": "audio", "start", "length", "offset", "file", "gain_db"?, "source_bpm"?, "pitch"?}]}]
// plus `masterChain`, the devices on the master. Times are beats; note starts are relative to
// their clip. A whole device chain runs as ONE bridged plugin (one helper).
//   group    a submix: its tracks sum into it, then its chain, fader and pan apply
//   return   fed by sends (Tracktion aux busses, numbered by track index), post-fader
// Tracks use the spec's -3 dB constant-power pan law; "prefader" tracks play at unity instead.
// `realtime`: the helpers run their realtime endpoints (playback) instead of blocking per block (renders).
static bool buildProjectTracks (te::Edit& edit, const juce::Array<juce::var>& spec, const juce::var& masterChain, bool realtime)
{
    for (auto* t : te::getAudioTracks (edit))
        edit.deleteTrack (t);                               // the new edit's default track

    // 1. the tracks themselves, in order, each after its previous sibling
    juce::Array<te::Track*> made;
    std::map<te::Track*, te::Track*> lastIn;                // parent (nullptr: top level) -> its last track
    for (auto& t : spec)
    {
        const int parentIndex = t.getProperty ("parent", -1);
        if (parentIndex >= made.size() || (parentIndex >= 0 && dynamic_cast<te::FolderTrack*> (made[parentIndex]) == nullptr))
            return std::cerr << "track " << made.size() << ": its group must be an earlier group track\n", false;
        auto* parent = parentIndex >= 0 ? made[parentIndex] : nullptr;
        auto*& previous = lastIn[parent];
        const auto at = previous != nullptr || parent != nullptr ? te::TrackInsertPoint (parent, previous)
                                                                 : te::TrackInsertPoint::getEndOfTracks (edit);
        te::Track* track = t["kind"].toString() == "group"
                             ? static_cast<te::Track*> (edit.insertNewFolderTrack (at, nullptr, true).get())
                             : static_cast<te::Track*> (edit.insertNewAudioTrack (at, nullptr).get());
        if (track == nullptr)
            return std::cerr << "could not create track " << made.size() << "\n", false;
        made.add (previous = track);
    }

    // 2. what is on them
    const auto time = [&edit] (double beats) { return edit.tempoSequence.toTime (te::BeatPosition::fromBeats (beats)); };
    for (int i = 0; i < spec.size(); ++i)
    {
        const auto& t = spec.getReference (i);
        auto* audio = dynamic_cast<te::AudioTrack*> (made[i]);
        auto* folder = dynamic_cast<te::FolderTrack*> (made[i]);

        if (auto* clips = t["clips"].getArray(); clips != nullptr && audio != nullptr)
            for (auto& c : *clips)
            {
                const double start = c["start"], length = c["length"];
                const te::TimeRange range (time (start), time (start + length));

                if (c["type"].toString() == "audio")
                {
                    const juce::File file (c["file"].toString());
                    // "offset" is seconds into the file. Tracktion counts a clip's offset in song
                    // time, which for a stretched clip runs at song tempo / file tempo of the file's.
                    const double fileBpm = c.getProperty ("source_bpm", 0.0);
                    const double songBpm = edit.tempoSequence.getTempo (0)->getBpm();
                    const double offset = (double) c.getProperty ("offset", 0.0) * (fileBpm > 0.0 ? fileBpm / songBpm : 1.0);
                    auto clip = audio->insertWaveClip (file.getFileNameWithoutExtension(), file,
                                                       { range, te::TimeDuration::fromSeconds (offset) }, false);
                    if (clip == nullptr)
                        return std::cerr << "could not insert audio clip " << file.getFullPathName() << "\n", false;
                    clip->setAutoPitch (false);
                    clip->setUsesProxy (false);
                    // "source_bpm": the file's own tempo; the clip then follows the song's tempo
                    // (time-stretch). "pitch": transposition in semitones. Neither: the file as it is.
                    const double sourceBpm = fileBpm, pitch = c.getProperty ("pitch", 0.0);
                    clip->setTimeStretchMode (sourceBpm > 0.0 || pitch != 0.0 ? te::TimeStretcher::signalsmithDefault
                                                                              : te::TimeStretcher::disabled);
                    if (sourceBpm > 0.0)
                        clip->getLoopInfo().setBpm (sourceBpm, te::AudioFile (edit.engine, file).getInfo());
                    clip->setAutoTempo (sourceBpm > 0.0);
                    clip->setPitchChange ((float) pitch);
                    clip->setResamplingQuality (te::ResamplingQuality::sincBest);
                    clip->setGainDB ((float) (double) c.getProperty ("gain_db", 0.0));
                    // Tracktion gives some sample-pack loops their whole loop's length when they are
                    // inserted (seen on a real file; cause not pinned down): put the clip back where
                    // the song has it.
                    clip->setPosition ({ range, te::TimeDuration::fromSeconds (offset) });
                }
                else if (auto clip = audio->insertMIDIClip (range, nullptr))
                {
                    if (auto* notes = c["notes"].getArray())
                        for (auto& n : *notes)
                            clip->getSequence().addNote ((int) n[0], te::BeatPosition::fromBeats ((double) n[1]),
                                                         te::BeatDuration::fromBeats ((double) n[2]), (int) n[3], 0, nullptr);
                }
            }

        // plugin order on a track: [aux return] [device chain] volume+pan, meter [aux sends]
        auto& plugins = made[i]->pluginList;
        int first = 0;
        if (t["kind"].toString() == "return")
        {
            auto in = edit.getPluginCache().createNewPlugin (te::AuxReturnPlugin::xmlTypeName, {});
            plugins.insertPlugin (in, first++, nullptr);
            dynamic_cast<te::AuxReturnPlugin&> (*in).busNumber = i;
        }
        if (! addChain (edit, plugins, t["chain"], first, "track " + juce::String (i), realtime, made))
            return false;
        if (auto* sends = t["sends"].getArray())
            for (auto& s : *sends)
            {
                auto out = edit.getPluginCache().createNewPlugin (te::AuxSendPlugin::xmlTypeName, {});
                plugins.insertPlugin (out, -1, nullptr);                 // last: after the fader
                auto& send = dynamic_cast<te::AuxSendPlugin&> (*out);
                send.busNumber = (int) s["to"];
                send.setGainDb ((float) (double) s["level_db"]);
                addAutomation (edit, *send.gain, s["automation"], [] (double db) { return te::decibelsToVolumeFaderPosition ((float) db); });
            }

        auto* volPan = audio != nullptr ? audio->getVolumePlugin() : folder != nullptr ? folder->getVolumePlugin() : nullptr;
        if (volPan == nullptr)
            return std::cerr << "track " << i << " has no fader\n", false;
        // "makeup_db": gain on top of the fader. The job gives a bus (group or return) the
        // pan law's 3.01 dB back, so it is transparent at centre.
        volPan->setPanLaw ((bool) t.getProperty ("prefader", false) ? te::PanLawLinear : te::PanLaw3dBCenter);
        volPan->setVolumeDb ((float) ((double) t.getProperty ("volume_db", 0.0) + (double) t.getProperty ("makeup_db", 0.0)));
        volPan->setPan ((float) (double) t.getProperty ("pan", 0.0));
        // "automation": {"volume_db": [[beat, dB]], "pan": [[beat, -1..1]]}; the make-up rides on the fader
        const double makeup = t.getProperty ("makeup_db", 0.0);
        addAutomation (edit, *volPan->volParam, t["automation"]["volume_db"],
                       [makeup] (double db) { return te::decibelsToVolumeFaderPosition ((float) (db + makeup)); });
        addAutomation (edit, *volPan->panParam, t["automation"]["pan"], [] (double pan) { return pan; });
        made[i]->setMute ((bool) t.getProperty ("mute", false));
    }
    return addChain (edit, edit.getMasterPluginList(), masterChain, 0, "master", realtime, made);
}

