/*
    daw_engine — the engine process: Tracktion (the patched fork) with every device chain hosted
    out of process by plughost. Driven by daw_project/render.py.

        daw_engine render  job.json    one offline render
        daw_engine params  job.json    the parameters a plugin reports
        daw_engine session job.json    stays alive and plays in real time, taking commands

    Every answer is one line on stdout starting with "@@ " followed by JSON (the engine and its
    libraries also log to stdout). Problems are explained on stderr.

    render job   {"helper", "output", "sample_rate", "block", "tempo", "seconds", "sum_64bit",
                  "master_volume_db", "master_volume_automation"?: [[beat, dB]], "master_chain": [slot],
                  "project_tracks": [track]}
                 (tracks and slots: see buildProjectTracks in engine_host.h)
                 -> {"ok": true, "wrote_audio": bool, "render_s", "bridged": [per-helper report]}
                 Tracktion writes no file when the whole render is silent: wrote_audio is false.
    params job   {"helper", "plugin": slot}
                 -> {"ok": true, "params": [{"id","title","units","value","default","steps"}]}
    session job  {"helper", "sample_rate", "block", "sum_64bit", "device": "none" | "coreaudio",
                  "device_name"?}
                 "none" plays into a virtual device paced to the clock (tests, no sound).
                 Then one JSON command per stdin line, one "@@ " reply each:
                   {"cmd": "load", "job": <render job without output/seconds>}
                   {"cmd": "play", "beats"?}   {"cmd": "stop"}   {"cmd": "seek", "beats"}
                   {"cmd": "position"}         {"cmd": "quit"}
                 load, play, stop, seek and position answer {"ok", "beats", "seconds", "playing"}.
*/
#include "engine_host.h"

#include <cmath>
#include <deque>
#include <memory>

static void reply (const juce::var& v) { std::cout << "@@ " << juce::JSON::toString (v, true) << std::endl; }

static juce::var failure (const juce::String& why)
{
    auto* o = new juce::DynamicObject();
    o->setProperty ("ok", false);
    o->setProperty ("error", why);
    return o;
}

// The engine with the Plughost format registered. One per process.
struct Host
{
    explicit Host (const juce::var& job)
        : engine ("daw_engine", std::make_unique<HeadlessUI>(), std::make_unique<BridgeBehaviour>())
    {
        // double-precision sums at mix points; set either way so a stored setting never leaks in
        engine.getPropertyStorage().setProperty (te::SettingID::use64Bit, (bool) job.getProperty ("sum_64bit", true));
        engine.getPluginManager().pluginFormatManager.addFormat (std::make_unique<PlughostFormat> (job["helper"].toString()));
        engine.getPluginManager().createBuiltInType<native::NativeDevice>();
    }

    // A new edit holding the job's project, or null (the reason is on stderr).
    std::unique_ptr<te::Edit> build (const juce::var& job, te::Edit::EditRole role, bool realtime)
    {
        auto* tracks = job["project_tracks"].getArray();
        auto edit = te::Edit::createSingleTrackEdit (engine, role);
        if (tracks == nullptr || edit == nullptr)
            return std::cerr << "the job has no project_tracks\n", nullptr;
        edit->tempoSequence.getTempo (0)->setBpm ((double) job.getProperty ("tempo", 120.0));
        edit->getMasterVolumePlugin()->setVolumeDb ((float) (double) job.getProperty ("master_volume_db", 0.0));
        addAutomation (*edit, *edit->getMasterVolumePlugin()->volParam, job["master_volume_automation"],
                       [] (double db) { return te::decibelsToVolumeFaderPosition ((float) db); });
        if (! buildProjectTracks (*edit, *tracks, job["master_chain"], realtime))
            return nullptr;
        return edit;
    }

    te::Engine engine;
};

//==============================================================================
static int render (const juce::var& job)
{
    Host host (job);
    auto edit = host.build (job, te::Edit::EditRole::forRendering, false);
    if (edit == nullptr)
        return 1;

    const juce::File outFile (job["output"].toString());
    outFile.deleteFile();                                  // Tracktion's writer appends to an existing file
    te::Renderer::Parameters params (*edit);
    params.destFile = outFile;
    params.audioFormat = host.engine.getAudioFileFormatManager().getWavFormat();
    params.bitDepth = 32;
    params.sampleRateForAudio = (double) job.getProperty ("sample_rate", 48000.0);
    params.blockSizeForAudio = (int) job.getProperty ("block", 512);
    // "start": where in the song the render begins (seconds); "seconds": how long it is
    params.time = te::TimeRange (te::TimePosition::fromSeconds ((double) job.getProperty ("start", 0.0)),
                                 te::TimeDuration::fromSeconds ((double) job.getProperty ("seconds", 8.0)));
    params.tracksToDo = te::toBitSet (te::getAllTracks (*edit));
    params.useMasterPlugins = true;                        // off by default: the master chain would be skipped
    const auto t0 = Clock::now();
    const auto rendered = te::Renderer::renderToFile ("render", params);

    auto* report = new juce::DynamicObject();
    const juce::var reportVar (report);
    report->setProperty ("ok", true);
    report->setProperty ("wrote_audio", rendered.existsAsFile());
    report->setProperty ("render_s", std::chrono::duration<double> (Clock::now() - t0).count());
    juce::Array<juce::var> bridged;
    for (auto* inst : PlughostInstance::instances())
        bridged.add (inst->report());
    report->setProperty ("bridged", bridged);
    reply (reportVar);
    return 0;
}

//==============================================================================
static int params (const juce::var& job)
{
    // No engine needed: open the plugin in a helper, ask, close.
    auto* spec = new juce::DynamicObject();
    const juce::var specVar (spec);
    spec->setProperty ("slots", juce::Array<juce::var> { job["plugin"] });
    spec->setProperty ("sr", 48000.0);
    spec->setProperty ("block", 512);
    char err[1024] = {};
    auto* bridge = ph_open (job["helper"].toString().toRawUTF8(), juce::JSON::toString (specVar, true).toRawUTF8(), err, sizeof (err));
    if (bridge == nullptr)
        return std::cerr << "could not load the plugin: " << err << "\n", 1;
    size_t n = 0;
    const auto* json = ph_parameters_json (bridge, 0, &n);
    auto* report = new juce::DynamicObject();
    const juce::var reportVar (report);
    report->setProperty ("ok", json != nullptr);
    if (json != nullptr)
        report->setProperty ("params", juce::JSON::parse (juce::String::fromUTF8 ((const char*) json, (int) n)));
    else
        std::cerr << "parameters: " << ph_last_error (bridge) << "\n";
    reply (reportVar);
    ph_close (bridge);
    return json != nullptr ? 0 : 1;
}

//==============================================================================
// A live engine: one edit at a time, playing through a device, steered by commands.
struct Session
{
    explicit Session (const juce::var& job)
        : host (job), sampleRate ((double) job.getProperty ("sample_rate", 48000.0)), block ((int) job.getProperty ("block", 512)),
          virtualDevice (job.getProperty ("device", "none").toString() != "coreaudio")
    {
        auto& devices = host.engine.getDeviceManager();
        if (virtualDevice)
        {
            te::HostedAudioDeviceInterface::Parameters p;
            p.sampleRate = sampleRate; p.blockSize = block; p.inputChannels = 0; p.outputChannels = 2;
            devices.getHostedAudioDeviceInterface().initialise (p);
            devices.getHostedAudioDeviceInterface().prepareToPlay (sampleRate, block);
            clock = std::thread ([this] { runVirtualDevice(); });
        }
        else
        {
            devices.initialise (0, 2);
            auto setup = devices.deviceManager.getAudioDeviceSetup();
            if (job.hasProperty ("device_name"))
                setup.outputDeviceName = job["device_name"].toString();
            setup.sampleRate = sampleRate;
            setup.bufferSize = block;
            if (auto error = devices.deviceManager.setAudioDeviceSetup (setup, true); error.isNotEmpty())
                std::cerr << "audio device: " << error << "\n";
        }
    }

    ~Session()
    {
        alive = false;
        if (clock.joinable())
            clock.join();
        if (edit != nullptr)
            edit->getTransport().stop (false, false);
    }

    // The virtual device: one block per period, paced to the wall clock, as hardware would.
    void runVirtualDevice()
    {
        auto& hosted = host.engine.getDeviceManager().getHostedAudioDeviceInterface();
        const auto period = std::chrono::duration_cast<Clock::duration> (std::chrono::duration<double> (block / sampleRate));
        juce::AudioBuffer<float> buffer (2, block);
        juce::MidiBuffer midi;
        auto next = Clock::now();
        while (alive)
        {
            std::this_thread::sleep_until (next);
            next = std::max (next + period, Clock::now() - 10 * period);     // never try to catch up a long pause
            const std::lock_guard<std::mutex> lock (blockLock);
            if (! driving)                                 // tested under the lock: load() waits on it
                continue;
            buffer.clear();
            midi.clear();
            hosted.processBlock (buffer, midi);
        }
    }

    juce::var state (bool ok = true)
    {
        auto* o = new juce::DynamicObject();
        o->setProperty ("ok", ok);
        if (edit != nullptr)
        {
            const auto now = edit->getTransport().getPosition();
            o->setProperty ("beats", edit->tempoSequence.toBeats (now).inBeats());
            o->setProperty ("seconds", now.inSeconds());
            o->setProperty ("playing", edit->getTransport().isPlaying());
        }
        return o;
    }

    void seek (double beats)
    {
        if (! std::isfinite (beats))
            return;
        edit->getTransport().setPosition (edit->tempoSequence.toTime (te::BeatPosition::fromBeats (juce::jmax (0.0, beats))));
    }

    juce::var handle (const juce::var& command)
    {
        const auto cmd = command["cmd"].toString();
        if (cmd == "load")
        {
            // Rebuild with the device idle: Tracktion (re)allocates the playback context here,
            // as in its hosted-device examples, before any block is asked of it.
            driving = false;
            { const std::lock_guard<std::mutex> lock (blockLock); }       // let a block in flight finish
            if (edit != nullptr)
                edit->getTransport().stop (false, false);
            edit.reset();
            edit = host.build (command["job"], te::Edit::EditRole::forEditing, true);
            if (edit == nullptr)
            {
                driving = true;
                return failure ("could not build the project (see stderr)");
            }
            edit->playInStopEnabled = true;
            edit->getTransport().ensureContextAllocated (true);
            if (virtualDevice)
                edit->restartPlayback();
            edit->getTransport().setPosition (te::TimePosition());
            driving = true;
            return state();
        }
        if (edit == nullptr)
            return failure ("no project loaded");
        auto& transport = edit->getTransport();
        if (cmd == "play")
        {
            if (command.hasProperty ("beats"))
                seek ((double) command["beats"]);
            // the context is (re)built asynchronously: pump messages until play() sticks
            for (int i = 0; i < 300 && ! transport.isPlaying(); ++i)
            {
                juce::MessageManager::getInstance()->runDispatchLoopUntil (10);
                transport.play (false);
            }
            return transport.isPlaying() ? state() : failure ("the transport did not start");
        }
        if (cmd == "stop")
        {
            transport.stop (false, false);
            return state();
        }
        if (cmd == "seek")
        {
            seek ((double) command["beats"]);
            return state();
        }
        if (cmd == "position")
            return state();
        return failure ("unknown command " + cmd);
    }

    Host host;
    const double sampleRate;
    const int block;
    const bool virtualDevice;
    std::unique_ptr<te::Edit> edit;
    std::atomic<bool> alive { true }, driving { true };
    std::mutex blockLock;
    std::thread clock;
};

static int session (const juce::var& job)
{
    Session live (job);

    // stdin on its own thread; commands run here, on the message thread, between pumps. The
    // thread outlives this function (it blocks in getline), so it shares the queue by pointer.
    struct Inbox { std::mutex lock; std::deque<std::string> lines; std::atomic<bool> closed { false }; };
    const auto inbox = std::make_shared<Inbox>();
    std::thread ([inbox]
    {
        for (std::string line; std::getline (std::cin, line);)
        {
            const std::lock_guard<std::mutex> lock (inbox->lock);
            inbox->lines.push_back (line);
        }
        inbox->closed = true;                              // the parent went away: stop playing
    }).detach();

    auto* ready = new juce::DynamicObject();
    ready->setProperty ("ok", true);
    ready->setProperty ("ready", true);
    reply (juce::var (ready));

    for (;;)
    {
        juce::MessageManager::getInstance()->runDispatchLoopUntil (10);
        std::string line;
        {
            const std::lock_guard<std::mutex> lock (inbox->lock);
            if (inbox->lines.empty())
            {
                if (inbox->closed) return 0;
                continue;
            }
            line = inbox->lines.front();
            inbox->lines.pop_front();
        }
        const auto command = juce::JSON::parse (juce::String (line));
        if (command["cmd"].toString() == "quit")
        {
            reply (live.state());
            return 0;
        }
        reply (command.isObject() ? live.handle (command) : failure ("not a JSON command"));
    }
}

//==============================================================================
int main (int argc, char** argv)
{
    juce::ScopedJuceInitialiser_GUI init;
    if (argc < 3)
        return std::cerr << "usage: daw_engine render|params|session job.json\n", 2;
    const juce::String mode (argv[1]);
    const auto job = juce::JSON::parse (juce::File::getCurrentWorkingDirectory().getChildFile (argv[2]));
    if (! job.isObject())
        return std::cerr << "could not read the job file\n", 2;
    if (mode == "render")  return render (job);
    if (mode == "params")  return params (job);
    if (mode == "session") return session (job);
    return std::cerr << "unknown mode " << mode << "\n", 2;
}
