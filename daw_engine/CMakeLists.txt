cmake_minimum_required(VERSION 3.15)
project(daw_engine VERSION 0.1.0)

# The engine: the patched Tracktion Engine (with JUCE) + the plughost bridge static library.
#   sh daw_bench/tracktion_patches/apply.sh                                    # build/tracktion_fork
#   cargo build --release --manifest-path daw_bench/plughost_bridge/Cargo.toml --target-dir build/plughost_bridge
#   cmake -S daw_engine -B build/daw_engine -DCMAKE_BUILD_TYPE=Release && cmake --build build/daw_engine -j 10
# plus the plughost helper app (daw_bench/host_bakeoff/README.md). GPLv3 build.
set(TRACKTION_ENGINE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../build/tracktion_fork"
    CACHE PATH "The patched tracktion_engine tree (daw_bench/tracktion_patches/apply.sh)")
set(PLUGHOST_BRIDGE_LIB "${CMAKE_CURRENT_SOURCE_DIR}/../build/plughost_bridge/release/libplughost_bridge.a"
    CACHE FILEPATH "libplughost_bridge.a")

if (APPLE)
    set(CMAKE_OSX_DEPLOYMENT_TARGET "15.0" CACHE INTERNAL "")   # plughost requires macOS 15+
endif()

set(TE_ADD_EXAMPLES OFF CACHE BOOL "" FORCE)
add_subdirectory(${TRACKTION_ENGINE_DIR} tracktion_build)

juce_add_console_app(daw_engine NEEDS_CURL FALSE NEEDS_WEB_BROWSER FALSE)
juce_generate_juce_header(daw_engine)
target_compile_features(daw_engine PRIVATE cxx_std_20)
target_sources(daw_engine PRIVATE daw_engine.cpp)

# Signalsmith Stretch (MIT, header-only) for time-stretch and transposition: clone
# signalsmith-stretch and signalsmith-linear next to each other in THIRD_PARTY_DIR.
set(THIRD_PARTY_DIR "$ENV{HOME}/Documents/third_party"
    CACHE PATH "Directory holding signalsmith-stretch and signalsmith-linear")
target_include_directories(daw_engine PRIVATE "${THIRD_PARTY_DIR}" "${THIRD_PARTY_DIR}/signalsmith-stretch/include")

target_compile_definitions(daw_engine PRIVATE
    TRACKTION_ENABLE_TIMESTRETCH_SIGNALSMITH=1
    JUCE_PLUGINHOST_AU=1
    JUCE_PLUGINHOST_VST3=1
    JUCE_MODAL_LOOPS_PERMITTED=1
    JUCE_USE_CURL=0
    JUCE_WEB_BROWSER=0
    TRACKTION_LOG_DEVICES=0)

target_link_libraries(daw_engine PRIVATE
    tracktion::tracktion_core
    tracktion::tracktion_engine
    tracktion::tracktion_graph
    juce::juce_audio_devices
    juce::juce_audio_processors
    juce::juce_audio_utils
    ${PLUGHOST_BRIDGE_LIB}
    "-framework CoreFoundation" "-framework Security" "-framework SystemConfiguration"
    "-framework AudioToolbox" "-framework AVFAudio" "-framework CoreAudioKit" "-framework AppKit")

if (APPLE)
    target_compile_options(daw_engine PRIVATE "-fno-aligned-allocation")
endif()
