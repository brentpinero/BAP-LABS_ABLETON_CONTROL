/*
    bridge_probe — Phase 1 spike: Tracktion Engine hosting plugins out of process through
    plughost (Rust), via a custom JUCE AudioPluginFormat ("Plughost") and the C ABI in
    ../plughost_bridge.h. Tracktion sees ordinary ExternalPlugins; delay compensation,
    automation and transport all go through Tracktion's own code.

    The bridged instance has two audio paths:
      offline (the Renderer sets setNonRealtime(true)): blocking ph_process per block
      realtime (playback):                             plughost's RealtimeEndpoint, one call per
                                                       quantum, never blocking the audio thread
    and reports each path's latency to Tracktion (the endpoint adds latency_quanta * quantum).

    usage: bridge_probe job.json      (prints a JSON report on stdout)
    job: { "mode": "offline" | "realtime",
           "plugin": "bridge" | "native",              native = in-process VST3 (the control)
           "bundle": "/Library/.../Serum2.vst3", "class_name": "Serum 2", "class_id": "<32 hex>",
           "component_state": path?,  "tracks": N, "sample_rate": 44100, "block": 128,
           "tempo": 126, "seconds": 8, "output": "out.wav",
           "helper": "<plughost-helper executable>", "latency_quanta": 1,
           "chain": [{"bundle", "class_name"}, ...]?   per-track plugin chain instead of bundle/
                                                       class_name (bridge: ONE helper per track)
           "audio_file": path?                         tracks play this clip instead of MIDI notes
           "device": "coreaudio"?, "device_name": "MacBook Pro Speakers", "workgroup": true
                 realtime on a real CoreAudio device: Tracktion's own DeviceManager drives the
                 edit (and joins the device's audio workgroup); output is recorded, then zeroed
                 so nothing reaches the speakers. Without "device", a paced thread drives
                 Tracktion's HostedAudioDeviceInterface.
           "prespawn_parallel": 8                      bridges: start every helper up front, this
                                                       many at once, before playback
           "set_params": [{"slot","title","value"}]?   bridged plugin parameters (0..1) to set
           "list_params": true?                        report the first bridged plugin's parameters
           "add_note": true?                           one more note in the first MIDI clip
           "sum_64bit": true?                          double-precision sums at every mix point
           "save_edit": path?                          write the edit (plugin state included) as XML
           "load_edit": path?                          play that saved edit instead of building one }
*/

// System headers first: JuceHeader brings in `using namespace juce` (Point, AudioBuffer clash).
#include <CoreAudio/CoreAudio.h>
#include <os/workgroup.h>
#include <servers/bootstrap.h>
#include <JuceHeader.h>
#include "../plughost_bridge.h"
#include <atomic>
#include <chrono>
#include <mach/mach.h>
#include <mach/mach_time.h>
#include <mach/thread_policy.h>
#include <pthread.h>
#include <iostream>
#include <map>
#include <mutex>
#include <thread>

namespace te = tracktion;
using Clock = std::chrono::steady_clock;

#include "../../../daw_engine/engine_host.h"

//==============================================================================
// Sits between the CoreAudio device and Tracktion's DeviceManager: times each engine callback,
// records the output once armed, then zeroes it so nothing plays through the speakers.
struct DeviceTimer : public juce::AudioIODeviceCallback
{
    DeviceTimer (juce::AudioIODeviceCallback& e, int maxCallbacks, int block)
        : engineCallback (e), ms ((size_t) maxCallbacks), sizes ((size_t) maxCallbacks),
          rec ((size_t) maxCallbacks * (size_t) block * 2), maxBlock (block) {}

    void audioDeviceIOCallbackWithContext (const float* const* in, int numIns, float* const* out, int numOuts,
                                           int n, const juce::AudioIODeviceCallbackContext& ctx) override
    {
        const auto t = Clock::now();
        engineCallback.audioDeviceIOCallbackWithContext (in, numIns, out, numOuts, n, ctx);
        const double took = std::chrono::duration<double, std::milli> (Clock::now() - t).count();
        const int i = count.load (std::memory_order_relaxed);
        if (armed.load (std::memory_order_relaxed) && i < (int) ms.size())
        {
            ms[(size_t) i] = took;
            sizes[(size_t) i] = n;
            for (int s = 0; s < juce::jmin (n, maxBlock); ++s)
                for (int c = 0; c < 2; ++c)
                    rec[((size_t) i * (size_t) maxBlock + (size_t) s) * 2 + (size_t) c]
                        = c < numOuts && out[c] != nullptr ? out[c][s] : 0.0f;
            count.store (i + 1, std::memory_order_release);
        }
        for (int c = 0; c < numOuts; ++c)
            if (out[c] != nullptr) juce::FloatVectorOperations::clear (out[c], n);
    }
    void audioDeviceAboutToStart (juce::AudioIODevice* d) override { engineCallback.audioDeviceAboutToStart (d); }
    void audioDeviceStopped() override                             { engineCallback.audioDeviceStopped(); }
    void audioDeviceError (const juce::String& e) override         { engineCallback.audioDeviceError (e); }

    juce::AudioIODeviceCallback& engineCallback;
    std::vector<double> ms;
    std::vector<int> sizes;
    std::vector<float> rec;
    const int maxBlock;
    std::atomic<int> count { 0 };
    std::atomic<bool> armed { false };
};

//==============================================================================
// The audio device's IO workgroup (retained), looked up by device name; nullptr if none.
static os_workgroup_t deviceWorkgroup (const juce::String& name)
{
    AudioObjectPropertyAddress pa { kAudioHardwarePropertyDevices, kAudioObjectPropertyScopeGlobal,
                                    kAudioObjectPropertyElementMain };
    UInt32 size = 0;
    if (AudioObjectGetPropertyDataSize (kAudioObjectSystemObject, &pa, 0, nullptr, &size) != noErr) return nullptr;
    std::vector<AudioDeviceID> ids (size / sizeof (AudioDeviceID));
    if (AudioObjectGetPropertyData (kAudioObjectSystemObject, &pa, 0, nullptr, &size, ids.data()) != noErr) return nullptr;
    for (auto id : ids)
    {
        CFStringRef cf = nullptr;
        pa.mSelector = kAudioObjectPropertyName;
        size = sizeof (cf);
        if (AudioObjectGetPropertyData (id, &pa, 0, nullptr, &size, &cf) != noErr || cf == nullptr) continue;
        const auto found = juce::String::fromCFString (cf);
        CFRelease (cf);
        if (found != name) continue;
        os_workgroup_t wg = nullptr;
        pa.mSelector = kAudioDevicePropertyIOThreadOSWorkgroup;
        size = sizeof (wg);
        if (AudioObjectGetPropertyData (id, &pa, 0, nullptr, &size, &wg) == noErr) return wg;
    }
    return nullptr;
}

// Serves the device workgroup's Mach port to helper processes, so their realtime workers join
// the device's workgroup (one, shared) instead of each creating an interval of its own through
// coreaudiod. Helpers find the service by the name in PLUGHOST_WORKGROUP_SERVICE (inherited) and
// send one request; each reply carries a send right to the port. The same rendezvous Chromium
// uses to hand Mach ports to its child processes (bootstrap_check_in on a per-process name).
struct WorkgroupBroker
{
    static constexpr mach_msg_id_t requestId = 0x50485747;   // "PHWG", as in the helper

    bool start (os_workgroup_t wg)
    {
        if (wg == nullptr || os_workgroup_copy_port (wg, &workgroupPort) != 0) return false;
        name = "com.serumllm.bridge.workgroup." + std::to_string (getpid());
        if (bootstrap_check_in (bootstrap_port, name.c_str(), &service) != KERN_SUCCESS) return false;
        setenv ("PLUGHOST_WORKGROUP_SERVICE", name.c_str(), 1);
        thread = std::thread ([this] { serve(); });
        return true;
    }

    ~WorkgroupBroker()
    {
        stop = true;
        if (thread.joinable()) thread.join();
        if (service != MACH_PORT_NULL) mach_port_mod_refs (mach_task_self(), service, MACH_PORT_RIGHT_RECEIVE, -1);
        if (workgroupPort != MACH_PORT_NULL) mach_port_deallocate (mach_task_self(), workgroupPort);
        unsetenv ("PLUGHOST_WORKGROUP_SERVICE");
    }

    std::atomic<int> served { 0 };
    std::string name;

private:
    void serve()
    {
        struct { mach_msg_header_t header; char room[256]; } request;
        struct Reply { mach_msg_header_t header; mach_msg_body_t body; mach_msg_port_descriptor_t port; };
        while (! stop)
        {
            request.header = {};
            const auto kr = mach_msg (&request.header, MACH_RCV_MSG | MACH_RCV_TIMEOUT, 0, sizeof (request),
                                      service, 100, MACH_PORT_NULL);
            if (kr != KERN_SUCCESS) continue;   // timed out: check `stop`
            if (request.header.msgh_id != requestId || request.header.msgh_remote_port == MACH_PORT_NULL)
            {
                mach_msg_destroy (&request.header);
                continue;
            }
            Reply reply {};
            reply.header.msgh_bits = MACH_MSGH_BITS (MACH_MSG_TYPE_MOVE_SEND_ONCE, 0) | MACH_MSGH_BITS_COMPLEX;
            reply.header.msgh_size = sizeof (reply);
            reply.header.msgh_remote_port = request.header.msgh_remote_port;
            reply.header.msgh_id = requestId + 100;
            reply.body.msgh_descriptor_count = 1;
            reply.port.name = workgroupPort;
            reply.port.disposition = MACH_MSG_TYPE_COPY_SEND;
            reply.port.type = MACH_MSG_PORT_DESCRIPTOR;
            if (mach_msg (&reply.header, MACH_SEND_MSG | MACH_SEND_TIMEOUT, sizeof (reply), 0, MACH_PORT_NULL,
                          100, MACH_PORT_NULL) == KERN_SUCCESS)
                served.fetch_add (1);
        }
    }

    mach_port_t service = MACH_PORT_NULL, workgroupPort = MACH_PORT_NULL;
    std::atomic<bool> stop { false };
    std::thread thread;
};

static juce::MemoryBlock vstpreset (const juce::String& classId, const juce::MemoryBlock& comp)
{
    juce::MemoryOutputStream o;
    o.write ("VST3", 4); o.writeInt (1); o.write (classId.toRawUTF8(), 32);
    o.writeInt64 (48 + (juce::int64) comp.getSize());
    o.write (comp.getData(), comp.getSize());
    o.write ("List", 4); o.writeInt (1); o.write ("Comp", 4);
    o.writeInt64 (48); o.writeInt64 ((juce::int64) comp.getSize());
    return o.getMemoryBlock();
}

static te::MidiClip* firstMidiClip (te::Edit& edit)
{
    for (auto* track : te::getAudioTracks (edit))
        for (auto* clip : track->getClips())
            if (auto* midi = dynamic_cast<te::MidiClip*> (clip))
                return midi;
    return nullptr;
}

static void printJson (const juce::var& v) { std::cout << juce::JSON::toString (v, true) << std::endl; }

int run (const juce::var& job)
{
    const juce::String mode = job["mode"], kind = job["plugin"], device = job["device"].toString();
    const bool onDevice = mode == "realtime" && device == "coreaudio";
    const double sr = job.getProperty ("sample_rate", 44100.0), tempo = job.getProperty ("tempo", 120.0),
                 seconds = job.getProperty ("seconds", 8.0);
    const int block = job.getProperty ("block", 128), numTracks = job.getProperty ("tracks", 1);
    const juce::String helper = job["helper"].toString();
    PlughostInstance::latencyQuanta = job.getProperty ("latency_quanta", 1);

    WorkgroupBroker broker;   // before the engine: it outlives every helper
    te::Engine engine { "bridge_probe", std::make_unique<HeadlessUI>(), std::make_unique<BridgeBehaviour>() };
    // double-precision sums at mix points; set either way so a stored setting never leaks in
    engine.getPropertyStorage().setProperty (te::SettingID::use64Bit, (bool) job.getProperty ("sum_64bit", false));
    auto& pm = engine.getPluginManager();
    auto* plughostFormat = new PlughostFormat (helper);
    pm.pluginFormatManager.addFormat (std::unique_ptr<juce::AudioPluginFormat> (plughostFormat));
    auto* report = new juce::DynamicObject();
    const juce::var reportVar (report);

    auto& tdm = engine.getDeviceManager();
    auto& jdm = tdm.deviceManager;
    auto& hosted = tdm.getHostedAudioDeviceInterface();
    std::unique_ptr<DeviceTimer> timed;
    const double period = block / sr;
    const int callbacks = (int) (seconds / period);
    if (onDevice)
    {
        // Tracktion's own device path, as the real engine will run: its DeviceManager is the
        // CoreAudio callback, and its graph threads join the device's audio workgroup. Its CPU
        // guard (silence output above 98% load) would hide overloads, so it is off.
        tdm.setCpuLimitBeforeMuting (1.0e9);
        te::EditPlaybackContext::enableAudioWorkgroup ((bool) job.getProperty ("workgroup", true));
        tdm.initialise (0, 2);
        jdm.setCurrentAudioDeviceType ("CoreAudio", true);
        auto setup = jdm.getAudioDeviceSetup();
        setup.outputDeviceName = job.getProperty ("device_name", "MacBook Pro Speakers").toString();
        setup.inputDeviceName = {};
        setup.useDefaultInputChannels = false;
        setup.inputChannels.clear();
        setup.useDefaultOutputChannels = true;
        setup.sampleRate = sr;
        setup.bufferSize = block;
        if (auto err = jdm.setAudioDeviceSetup (setup, true); err.isNotEmpty())
            return std::cerr << "device: " << err << "\n", 1;
        auto* dev = jdm.getCurrentAudioDevice();
        if (dev == nullptr) return std::cerr << "no audio device\n", 1;
        report->setProperty ("audio_device", dev->getTypeName() + "/" + dev->getName());
        report->setProperty ("device_rate", dev->getCurrentSampleRate());
        report->setProperty ("device_block", dev->getCurrentBufferSizeSamples());
        report->setProperty ("device_latency_out", dev->getOutputLatencyInSamples());
        if (dev->getCurrentSampleRate() != sr || dev->getCurrentBufferSizeSamples() != block)
            return std::cerr << "device runs at " << dev->getCurrentSampleRate() << " Hz / "
                             << dev->getCurrentBufferSizeSamples() << " samples, asked "
                             << sr << " / " << block << "\n", 1;
        const auto wg = jdm.getDeviceAudioWorkgroup();
        report->setProperty ("workgroup_valid", (bool) wg);
        report->setProperty ("workgroup_max_threads", (int) (wg ? wg.getMaxParallelThreadCount() : 0));
        report->setProperty ("engine_cpus", engine.getEngineBehaviour().getNumberOfCPUsToUseForAudio());
        // Bridged helpers join this device's workgroup instead of creating their own intervals.
        if ((bool) job.getProperty ("share_workgroup", false))
        {
            auto* wgDevice = deviceWorkgroup (setup.outputDeviceName);
            report->setProperty ("workgroup_shared", broker.start (wgDevice));
            if (wgDevice != nullptr) os_release (wgDevice);
        }
        // Put the timing wrapper between the device and Tracktion. DeviceManager inherits the
        // callback privately; a C-style cast is the one cast allowed to reach a private base.
        auto* engineCallback = (juce::AudioIODeviceCallback*) &tdm;
        timed = std::make_unique<DeviceTimer> (*engineCallback, callbacks, block);
        jdm.removeAudioCallback (engineCallback);
        jdm.addAudioCallback (timed.get());
    }
    else if (mode == "realtime")
    {
        te::HostedAudioDeviceInterface::Parameters p;
        p.sampleRate = sr; p.blockSize = block; p.inputChannels = 0; p.outputChannels = 2;
        hosted.initialise (p);
    }

    // Where the edit comes from. "load_edit": a saved edit file, played as it is (tracks,
    // clips, plugins and their state all come from the file). Otherwise the benchmark edit:
    // N identical tracks built from the job. (Native projects render through daw_engine.)
    const bool loading = job.hasProperty ("load_edit");
    const bool benchEdit = ! loading;

    // The chain each benchmark track gets: `chain` entries, or the single bundle/class_name.
    juce::Array<juce::var> chain;
    if (auto* c = job["chain"].getArray()) chain = *c;
    else
    {
        auto* one = new juce::DynamicObject();
        one->setProperty ("bundle", job["bundle"]);
        one->setProperty ("class_name", job["class_name"]);
        chain.add (juce::var (one));
    }

    // Plugin descriptions per track: ONE bridged plugin running the whole chain in one helper,
    // or one in-process VST3 per chain entry (the control).
    juce::Array<juce::PluginDescription> descs;
    if (benchEdit && kind == "bridge")
    {
        if (job["chain"].isArray())
            descs.add (PlughostFormat::describe (PlughostFormat::chainId (job["chain"], mode == "realtime")));
        else
        {
            auto* spec = new juce::DynamicObject();
            const juce::var specVar (spec);
            spec->setProperty ("realtime", mode == "realtime");
            spec->setProperty ("format", "vst3");
            spec->setProperty ("bundle", job["bundle"]);
            spec->setProperty ("class_name", job["class_name"]);
            if (job.hasProperty ("component_state")) spec->setProperty ("component_state", job["component_state"]);
            descs.add (PlughostFormat::describe ("plughost:" + juce::JSON::toString (specVar, true)));
        }
        if (int par = job.getProperty ("prespawn_parallel", 0); par > 0)
        {
            const auto t0 = Clock::now();
            plughostFormat->prespawn (descs[0].fileOrIdentifier, sr, block, numTracks, par);
            report->setProperty ("prespawn_s", std::chrono::duration<double> (Clock::now() - t0).count());
            report->setProperty ("prespawn_errors", plughostFormat->prespawnErrors.size());
            if (! plughostFormat->prespawnErrors.isEmpty())
                std::cerr << "prespawn: " << plughostFormat->prespawnErrors[0] << "\n";
        }
    }
    else if (benchEdit)
    {
        for (auto& entry : chain)
        {
            juce::OwnedArray<juce::PluginDescription> found;
            for (auto* f : pm.pluginFormatManager.getFormats())
                if (f->getName() == "VST3") f->findAllTypesForFile (found, entry["bundle"].toString());
            const juce::PluginDescription* match = nullptr;
            for (auto* d : found)
                if (entry["class_name"].isVoid() || d->name == entry["class_name"].toString()) { match = d; break; }
            if (match == nullptr)
                return std::cerr << "no VST3 class in " << entry["bundle"].toString() << "\n", 1;
            descs.add (*match);
            pm.knownPluginList.addType (*match);   // in-process plugins are found through the list
        }
    }

    const auto role = mode == "realtime" ? te::Edit::EditRole::forEditing : te::Edit::EditRole::forRendering;
    auto edit = loading ? te::Edit::createEditForExamining (engine, te::loadValueTree (juce::File (job["load_edit"].toString()), true), role)
                        : te::Edit::createSingleTrackEdit (engine, role);
    if (edit == nullptr)
        return std::cerr << "could not create or load the edit\n", 1;
    if (! loading)
    {
        edit->ensureNumberOfAudioTracks (numTracks);
        edit->tempoSequence.getTempo (0)->setBpm (tempo);
        edit->getMasterVolumePlugin()->setVolumeDb ((float) (double) job.getProperty ("master_volume_db", 0.0));
    }

    juce::MemoryBlock comp;
    if (job.hasProperty ("component_state")) juce::File (job["component_state"].toString()).loadFileAsData (comp);
    const juce::File audioFile (job["audio_file"].toString());
    const bool audioSource = job.hasProperty ("audio_file");

    const auto tBuild = Clock::now();
    if (benchEdit)
    for (auto* track : te::getAudioTracks (*edit))
    {
        if (audioSource)
        {
            // One audio clip for the whole length, feeding the chain.
            track->insertWaveClip ("source", audioFile, { { te::TimePosition(), te::TimeDuration::fromSeconds (seconds) },
                                                          te::TimeDuration() }, false);
        }
        else
        {
            // One MIDI clip: a note on every beat (alternating pitch) for the whole length.
            auto clip = track->insertMIDIClip ({ te::TimePosition(), te::TimeDuration::fromSeconds (seconds) }, nullptr);
            const int beats = (int) (seconds * tempo / 60.0);
            for (int b = 0; b < beats; ++b)
                clip->getSequence().addNote (b % 2 ? 41 : 36, te::BeatPosition::fromBeats (b),
                                             te::BeatDuration::fromBeats (0.75), 100, 0, nullptr);
        }
        int index = 0;
        for (auto& desc : descs)
        {
            auto plugin = edit->getPluginCache().createNewPlugin (te::ExternalPlugin::xmlTypeName, desc);
            track->pluginList.insertPlugin (plugin, index++, nullptr);
            if (auto* ext = dynamic_cast<te::ExternalPlugin*> (plugin.get()))
            {
                if (ext->getAudioPluginInstance() == nullptr)
                    return std::cerr << "plugin failed to load: " << ext->getLoadError() << "\n", 1;
                if (kind == "native" && comp.getSize() > 0 && descs.size() == 1)
                    if (auto* v3 = ext->getAudioPluginInstance()->getVST3Client())
                        v3->setPreset (vstpreset (job["class_id"].toString(), comp));
            }
        }
    }
    report->setProperty ("build_s", std::chrono::duration<double> (Clock::now() - tBuild).count());

    const juce::File outFile (job["output"].toString());
    outFile.deleteFile();
    report->setProperty ("mode", mode);
    report->setProperty ("plugin", kind);
    report->setProperty ("tracks", te::getAudioTracks (*edit).size());
    if (benchEdit)
        report->setProperty ("plugins_per_track", descs.size());

    // "set_params": [{"slot", "title", "value"}] applied to every bridged plugin (value 0..1).
    if (auto* sets = job["set_params"].getArray())
        for (auto* inst : PlughostInstance::instances())
            for (auto& s : *sets)
            {
                const int slot = s.getProperty ("slot", 0);
                if (! inst->setParameter (slot, inst->parameters (slot), s["title"].toString(), (double) s["value"]))
                    return std::cerr << "could not set parameter " << s["title"].toString() << "\n", 1;
            }
    if ((bool) job.getProperty ("list_params", false) && ! PlughostInstance::instances().isEmpty())
        report->setProperty ("params", PlughostInstance::instances().getFirst()->parameters (0));
    // "add_note": one more note in the first MIDI clip (bridge_bench.py's edit_format check).
    if ((bool) job.getProperty ("add_note", false))
        if (auto* midi = firstMidiClip (*edit))
            midi->getSequence().addNote (60, te::BeatPosition::fromBeats (0.5),
                                         te::BeatDuration::fromBeats (0.25), 90, 0, nullptr);
    // "save_edit": write the edit, with every plugin's state flushed into it, as XML.
    if (job.hasProperty ("save_edit"))
    {
        edit->flushState();
        report->setProperty ("saved", te::saveValueTree (juce::File (job["save_edit"].toString()), edit->state, true));
    }

    if (mode == "offline")
    {
        te::Renderer::Parameters params (*edit);
        params.destFile = outFile;
        params.audioFormat = engine.getAudioFileFormatManager().getWavFormat();
        params.bitDepth = 32;
        params.sampleRateForAudio = sr;
        params.blockSizeForAudio = block;
        params.time = te::TimeRange (te::TimePosition(), te::TimeDuration::fromSeconds (seconds));
        params.tracksToDo = te::toBitSet (te::getAllTracks (*edit));
        params.useMasterPlugins = true;                    // off by default: the master chain would be skipped
        const auto t0 = Clock::now();
        const auto rendered = te::Renderer::renderToFile ("bridge", params);
        report->setProperty ("render_s", std::chrono::duration<double> (Clock::now() - t0).count());
        report->setProperty ("ok", rendered.existsAsFile());
        juce::Array<juce::var> per;
        for (auto* inst : PlughostInstance::instances()) per.add (inst->report());
        report->setProperty ("bridged", per);
        printJson (reportVar);
        return rendered.existsAsFile() ? 0 : 1;
    }

    // Realtime. Paced: as Tracktion's EngineInPluginDemo, allocate the playback context on the
    // hosted device (forced, after the edit is built) and restart playback before playing.
    // Start-up: preparing every plugin (for bridges: starting each helper's realtime endpoint,
    // one after another on this thread) until the transport plays.
    const auto tStart = Clock::now();
    if (! onDevice)
        hosted.prepareToPlay (sr, block);
    edit->playInStopEnabled = true;
    edit->getTransport().ensureContextAllocated (true);
    if (! onDevice)
        edit->restartPlayback();
    edit->getTransport().setPosition (te::TimePosition());
    // The context is (re)built asynchronously: pump messages until play() sticks.
    for (int i = 0; i < 300 && ! edit->getTransport().isPlaying(); ++i)
    {
        juce::MessageManager::getInstance()->runDispatchLoopUntil (10);
        edit->getTransport().play (false);
    }
    if (! edit->getTransport().isPlaying())
        return std::cerr << "transport did not start\n", 1;
    report->setProperty ("playback_start_s", std::chrono::duration<double> (Clock::now() - tStart).count());
    report->setProperty ("workgroup_ports_served", broker.served.load());
    // Lets an external test (the kill test) act only once playback is running.
    if (job.hasProperty ("playing_marker"))
        juce::File (job["playing_marker"].toString()).replaceWithText ("playing");

    std::vector<float> rec;
    std::vector<double> cbMs;
    std::atomic<bool> done { false }, warmMarked { false };
    int overruns = 0, overrunsWarmup = 0;
    const double warmupS = job.getProperty ("warmup_s", 1.0);
    const int warmCallbacks = (int) (warmupS / period);
    int xrunsAtWarm = 0;
    std::vector<double> cpu;   // JUCE's device load (callback time / period, smoothed), per 50 ms

    // Control thread: marks the end of warm-up, polls/recovers bridged chains, samples load.
    auto startControl = [&]
    {
        return std::thread ([&]
        {
            const auto start = Clock::now();
            while (! done)
            {
                if (! warmMarked && std::chrono::duration<double> (Clock::now() - start).count() >= warmupS)
                {
                    for (auto* inst : PlughostInstance::instances()) inst->markWarm();
                    if (onDevice && jdm.getCurrentAudioDevice() != nullptr)
                        xrunsAtWarm = jdm.getCurrentAudioDevice()->getXRunCount();
                    warmMarked = true;
                }
                for (auto* inst : PlughostInstance::instances()) inst->pollAndRecover (300.0);
                if (onDevice && warmMarked) cpu.push_back (jdm.getCpuUsage());
                std::this_thread::sleep_for (std::chrono::milliseconds (50));
            }
        });
    };

    if (onDevice)
    {
        // The device calls back on its own IO thread; record `callbacks` of them from now on.
        timed->armed = true;
        auto control = startControl();
        const auto deadline = Clock::now() + std::chrono::duration<double> (seconds * 3 + 30);
        while (timed->count.load() < callbacks && Clock::now() < deadline)
            juce::MessageManager::getInstance()->runDispatchLoopUntil (10);
        timed->armed = false;
        done = true;
        control.join();
        auto* dev = jdm.getCurrentAudioDevice();
        const int xruns = dev != nullptr ? dev->getXRunCount() : -1;
        report->setProperty ("device_xruns", xruns - xrunsAtWarm);       // after warm-up
        report->setProperty ("device_xruns_warmup", xrunsAtWarm);
        const int got = timed->count.load();
        cbMs.assign (timed->ms.begin(), timed->ms.begin() + got);
        rec.assign (timed->rec.begin(), timed->rec.begin() + (size_t) got * (size_t) block * 2);
        int odd = 0;
        for (int i = 0; i < got; ++i) odd += timed->sizes[(size_t) i] != block;
        report->setProperty ("odd_block_sizes", odd);
        for (int i = 0; i < got; ++i)
            if (cbMs[(size_t) i] > period * 1e3) (i < warmCallbacks ? overrunsWarmup : overruns)++;
        if (! cpu.empty())
        {
            std::sort (cpu.begin(), cpu.end());
            report->setProperty ("cpu_load_median", cpu[cpu.size() / 2]);
            report->setProperty ("cpu_load_max", cpu.back());
        }
    }
    else
    {
        // Paced: drive the hosted device from a thread paced to wall-clock time, one block per
        // period, as an audio device would.
        rec.resize ((size_t) callbacks * block * 2);
        cbMs.resize ((size_t) callbacks);
        auto control = startControl();
        std::thread audio ([&]
        {
            // Real-time scheduling like a CoreAudio IO thread (and plughost's helper worker): the
            // time-constraint policy with period = one block and a computation budget of half of it.
            {
                mach_timebase_info_data_t tb;
                mach_timebase_info (&tb);
                const auto toAbs = [&] (double s) { return (uint32_t) (s * 1e9 * tb.denom / tb.numer); };
                thread_time_constraint_policy_data_t policy { toAbs (period), toAbs (period * 0.5),
                                                              toAbs (period), 1 };
                const auto kr = thread_policy_set (pthread_mach_thread_np (pthread_self()), THREAD_TIME_CONSTRAINT_POLICY,
                                                   (thread_policy_t) &policy, THREAD_TIME_CONSTRAINT_POLICY_COUNT);
                report->setProperty ("rt_policy", kr == KERN_SUCCESS);
            }
            juce::AudioBuffer<float> buf (2, block);
            juce::MidiBuffer midi;
            auto next = Clock::now();
            for (int i = 0; i < callbacks; ++i)
            {
                std::this_thread::sleep_until (next);
                const auto t = Clock::now();
                buf.clear();
                midi.clear();
                hosted.processBlock (buf, midi);
                const double ms = std::chrono::duration<double, std::milli> (Clock::now() - t).count();
                cbMs[(size_t) i] = ms;
                if (ms > period * 1e3) (i < warmCallbacks ? overrunsWarmup : overruns)++;
                for (int s = 0; s < block; ++s)
                    for (int c = 0; c < 2; ++c)
                        rec[((size_t) i * block + s) * 2 + c] = buf.getSample (c, s);
                next += std::chrono::duration_cast<Clock::duration> (std::chrono::duration<double> (period));
            }
            done = true;
        });
        while (! done) juce::MessageManager::getInstance()->runDispatchLoopUntil (10);
        audio.join();
        control.join();
        if (auto* dev = jdm.getCurrentAudioDevice())
            report->setProperty ("audio_device", dev->getTypeName() + "/" + dev->getName());
    }
    // Diagnostics: did the edit actually play?
    report->setProperty ("transport_playing", edit->getTransport().isPlaying());
    report->setProperty ("transport_position_s", edit->getTransport().getPosition().inSeconds());
    if (auto* out = tdm.getDefaultWaveOutDevice())
        report->setProperty ("default_wave_out", out->getName() + (out->isEnabled() ? " (enabled)" : " (disabled)"));
    edit->getTransport().stop (false, false);
    if (onDevice)
    {
        jdm.removeAudioCallback (timed.get());
        jdm.closeAudioDevice();
    }
    if (cbMs.empty())
        return std::cerr << "no callbacks recorded\n", 1;

    std::vector<double> sorted (cbMs);
    std::sort (sorted.begin(), sorted.end());
    report->setProperty ("block", block);
    report->setProperty ("period_ms", period * 1e3);
    report->setProperty ("callbacks", (int) cbMs.size());
    report->setProperty ("overruns", overruns);                 // after warm-up
    report->setProperty ("overruns_warmup", overrunsWarmup);
    report->setProperty ("warmup_s", warmupS);
    report->setProperty ("cb_ms_median", sorted[sorted.size() / 2]);
    report->setProperty ("cb_ms_p99", sorted[(size_t) (sorted.size() * 0.99)]);
    report->setProperty ("cb_ms_max", sorted.back());
    juce::Array<juce::var> per;
    for (auto* inst : PlughostInstance::instances()) per.add (inst->report());
    report->setProperty ("bridged", per);

    // Write the recording (32-bit float stereo).
    juce::WavAudioFormat wav;
    if (auto os = std::unique_ptr<juce::OutputStream> (outFile.createOutputStream()))
        if (auto w = std::unique_ptr<juce::AudioFormatWriter> (wav.createWriterFor (os.get(), sr, 2, 32, {}, 0)))
        {
            os.release();
            juce::AudioBuffer<float> b (2, (int) (rec.size() / 2));
            for (int s = 0; s < b.getNumSamples(); ++s)
                for (int c = 0; c < 2; ++c) b.setSample (c, s, rec[(size_t) s * 2 + c]);
            w->writeFromAudioSampleBuffer (b, 0, b.getNumSamples());
        }
    report->setProperty ("ok", true);
    printJson (reportVar);
    return 0;
}

int main (int argc, char** argv)
{
    juce::ScopedJuceInitialiser_GUI init;
    if (argc < 2) { std::cerr << "usage: bridge_probe job.json\n"; return 2; }
    const auto job = juce::JSON::parse (juce::File::getCurrentWorkingDirectory().getChildFile (argv[1]));
    return run (job);
}
