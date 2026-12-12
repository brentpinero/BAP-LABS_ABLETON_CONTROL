# Clones against Live

What is left of (Live's recording - the clone's render of the same input), relative to the recording,
over the whole band and below 4 kHz (Live's oversampled devices shift the phase of the top octave,
which leaves a large full-band figure for a difference that is a delay of under two samples).
Made by `python daw_bench/device_match/match.py`; the recordings themselves are not committed.

## Compressor: 21 of 24 takes scored, worst -45.7 dB, median -69.9 dB

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | as loaded | -141.9 | -142.0 | -144.5 |
| 001 | Threshold -16.0 dB | -69.9 | -69.4 | -68.1 |
| 002 | Threshold -41.0 dB | -60.0 | -59.7 | -71.3 |
| 003 | Threshold -16.0 dB, Ratio 1.18 : 1 | -58.4 | -57.9 | -60.8 |
| 004 | Threshold -16.0 dB, Attack 0.06 ms | -69.9 | -69.4 | -68.1 |
| 005 | Threshold -16.0 dB, Release 27.4 ms | -69.9 | -69.4 | -68.1 |
| 006 | Threshold -16.0 dB, Knee 2.7 dB | -70.5 | -70.0 | -66.6 |
| 007 | Threshold -16.0 dB, Model Peak | -66.2 | -65.7 | -66.5 |
| 008 | Threshold -16.0 dB, Env Mode Lin | no stand-in yet | | |
| 009 | Threshold -16.0 dB, Makeup On | -69.9 | -69.4 | -61.3 |
| 010 | Threshold -16.0 dB, Auto Release On/Off On | no stand-in yet | | |
| 011 | Threshold -16.0 dB, LookAhead 1 ms | -69.9 | -69.4 | -68.1 |
| 012 | Threshold -16.0 dB, Dry/Wet 15 % | -88.0 | -87.6 | -84.5 |
| 013 | Threshold -16.0 dB, Output -25.2 dB | -69.9 | -69.4 | -93.3 |
| 014 | Threshold -16.0 dB, Expansion Ratio 1 : 1.15 | -69.9 | -69.4 | -68.1 |
| 015 | Threshold 0.00 dB | -141.9 | -142.0 | -144.5 |
| 016 | Threshold -16.0 dB, Ratio 6.67 : 1 | -68.6 | -68.1 | -67.0 |
| 017 | Threshold -16.0 dB, Attack 178 ms | -71.8 | -71.3 | -72.0 |
| 018 | Threshold -16.0 dB, Release 1.91 s | -69.3 | -68.8 | -68.1 |
| 019 | Threshold -16.0 dB, Knee 15 dB | -45.7 | -45.9 | -50.2 |
| 020 | Threshold -16.0 dB, Model Expand | no stand-in yet | | |
| 021 | Threshold -16.0 dB, LookAhead 10 ms | -69.7 | -69.2 | -67.0 |
| 022 | Threshold -16.0 dB, Dry/Wet 85 % | -71.6 | -71.1 | -69.5 |
| 023 | Threshold -16.0 dB, Output 25.2 dB | -82.8 | -83.3 | -57.7 |

## Compressor in sets: 9 of 19 takes scored, worst -89.1 dB, median -117.1 dB; they cover 345 of the 356 devices in the saved sets

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | a setting used 228 times in the saved sets (09dea369) | -104.6 | -104.6 | -107.0 |
| 001 | a setting used 21 times in the saved sets (41ad3bdd) | -141.9 | -142.0 | -144.5 |
| 002 | a setting used 20 times in the saved sets (e835f2e8) | -117.1 | -117.6 | -117.6 |
| 003 | a setting used 20 times in the saved sets (4a81656c) | -123.7 | -129.0 | -122.9 |
| 004 | a setting used 20 times in the saved sets (c943115e) | -89.1 | -89.5 | -68.5 |
| 005 | a setting used 20 times in the saved sets (5b3020af) | -104.6 | -104.6 | -107.0 |
| 006 | a setting used 14 times in the saved sets (853ce3e4) | -104.6 | -104.6 | -107.0 |
| 007 | a setting used 2 times in the saved sets (e45e2dd8) | no stand-in yet | | |
| 008 | a setting used 1 times in the saved sets (2b3faaed) | -121.5 | -127.9 | -122.9 |
| 009 | a setting used 1 times in the saved sets (00038126) | -123.1 | -126.4 | -127.6 |
| 010 | a setting used 1 times in the saved sets (e771662f) | no stand-in yet | | |
| 011 | a setting used 1 times in the saved sets (73fb87b0) | no stand-in yet | | |
| 012 | a setting used 1 times in the saved sets (3364ace6) | no stand-in yet | | |
| 013 | a setting used 1 times in the saved sets (b0b639a9) | no stand-in yet | | |
| 014 | a setting used 1 times in the saved sets (bf915cd1) | no stand-in yet | | |
| 015 | a setting used 1 times in the saved sets (0248ed0d) | no stand-in yet | | |
| 016 | a setting used 1 times in the saved sets (6f7b44e4) | no stand-in yet | | |
| 017 | a setting used 1 times in the saved sets (9928f403) | no stand-in yet | | |
| 018 | a setting used 1 times in the saved sets (c989f48c) | no stand-in yet | | |

## Drum Cell in sets: 3 of 3 takes scored, worst -32.3 dB, median -32.8 dB; they cover 4 of the 4 devices in the saved sets

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | a setting used 2 times in the saved sets (899eef0f) | -32.3 | -33.3 | -0.4 |
| 001 | a setting used 1 times in the saved sets (9ff5a238) | -32.8 | -33.0 | -8.2 |
| 002 | a setting used 1 times in the saved sets (1a620312) | -32.8 | -33.0 | -8.2 |

## Drum Cell shape: 7 of 8 takes scored, worst -30.1 dB, median -30.1 dB

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | Voice_VelocityToVolume 0 | -30.1 | -30.6 | -4.4 |
| 001 | Voice_VelocityToVolume 1 | -34.6 | -37.7 | 6.0 |
| 002 | Voice_VelocityToVolume 0, Voice_Gain 0.5 | -30.1 | -30.6 | -10.4 |
| 003 | Voice_VelocityToVolume 0, Volume -6 | -30.1 | -30.6 | -10.4 |
| 004 | Voice_VelocityToVolume 0, Voice_PlaybackLength 1 | -30.1 | -30.6 | -4.4 |
| 005 | Voice_VelocityToVolume 0, Voice_PlaybackLength 1, Voice_Envelope_Hold 0.05, Voice_Envelope_Decay 0.1 | -31.6 | -33.0 | -4.4 |
| 006 | Voice_VelocityToVolume 0, Voice_PlaybackStart 0.1, Voice_PlaybackLength 0.5 | -30.3 | -30.4 | -11.5 |
| 007 | Voice_VelocityToVolume 0, Voice_Envelope_Mode 1 | no stand-in yet | | |

## Ducker keyed: 13 of 36 takes scored, worst -15.5 dB, median -15.5 dB; they cover 118 of the 210 devices in the saved sets

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | a setting used 20 times in the saved sets (e8b13de2) | -15.5 | -15.5 | -12.0 |
| 001 | a setting used 16 times in the saved sets (0d813519) | -15.5 | -15.5 | -12.0 |
| 002 | a setting used 12 times in the saved sets (cb90cf7f) | -15.5 | -15.5 | -12.0 |
| 003 | a setting used 10 times in the saved sets (c775363c) | -15.5 | -15.5 | -12.0 |
| 004 | a setting used 10 times in the saved sets (c5c18bf0) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 005 | a setting used 10 times in the saved sets (0569700b) | -15.5 | -15.5 | -12.0 |
| 006 | a setting used 8 times in the saved sets (4f285b4c) | -15.5 | -15.5 | -12.0 |
| 007 | a setting used 8 times in the saved sets (2e5df1c0) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 008 | a setting used 8 times in the saved sets (ffad7342) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 009 | a setting used 8 times in the saved sets (8cfa4486) | -15.5 | -15.5 | -12.0 |
| 010 | a setting used 8 times in the saved sets (3a607da7) | -15.5 | -15.5 | -12.0 |
| 011 | a setting used 8 times in the saved sets (bd9d5080) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 012 | a setting used 7 times in the saved sets (fd865676) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 013 | a setting used 7 times in the saved sets (d5356de9) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 014 | a setting used 6 times in the saved sets (8ee22162) | -15.5 | -15.5 | -12.0 |
| 015 | a setting used 6 times in the saved sets (01890487) | -15.5 | -15.5 | -12.0 |
| 016 | a setting used 6 times in the saved sets (1ca9d758) | -15.5 | -15.5 | -12.0 |
| 017 | a setting used 6 times in the saved sets (e6823061) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 018 | a setting used 6 times in the saved sets (c714912d) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 019 | a setting used 6 times in the saved sets (c2d0b8bc) | -15.5 | -15.5 | -12.0 |
| 020 | a setting used 5 times in the saved sets (9510bf4f) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 021 | a setting used 5 times in the saved sets (9b52782b) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 022 | a setting used 4 times in the saved sets (73abdbb6) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 023 | a setting used 3 times in the saved sets (909c3d8d) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 024 | a setting used 3 times in the saved sets (1cd77730) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 025 | a setting used 2 times in the saved sets (c1aa4eb8) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 026 | a setting used 2 times in the saved sets (62a60530) | -15.5 | -15.5 | -12.0 |
| 027 | a setting used 2 times in the saved sets (9e7a2157) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 028 | a setting used 1 times in the saved sets (652bade4) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 029 | a setting used 1 times in the saved sets (a600e2fe) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 030 | a setting used 1 times in the saved sets (94dffc0d) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 031 | a setting used 1 times in the saved sets (23c610a8) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 032 | a setting used 1 times in the saved sets (54951888) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 033 | a setting used 1 times in the saved sets (94b7cf20) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 034 | a setting used 1 times in the saved sets (b1a344a5) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 035 | a setting used 1 times in the saved sets (5fe94b81) | not keyed in the recording (it took a silent track of the stored name as its key) | | |

## Ducker real key: 13 of 36 takes scored, worst -32.1 dB, median -32.1 dB; they cover 118 of the 210 devices in the saved sets

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | a setting used 20 times in the saved sets (e8b13de2) | -32.1 | -32.1 | -21.1 |
| 001 | a setting used 16 times in the saved sets (0d813519) | -32.1 | -32.1 | -21.1 |
| 002 | a setting used 12 times in the saved sets (cb90cf7f) | -32.1 | -32.1 | -21.1 |
| 003 | a setting used 10 times in the saved sets (c775363c) | -32.1 | -32.1 | -21.1 |
| 004 | a setting used 10 times in the saved sets (c5c18bf0) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 005 | a setting used 10 times in the saved sets (0569700b) | -32.1 | -32.1 | -21.1 |
| 006 | a setting used 8 times in the saved sets (4f285b4c) | -32.1 | -32.1 | -21.1 |
| 007 | a setting used 8 times in the saved sets (2e5df1c0) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 008 | a setting used 8 times in the saved sets (ffad7342) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 009 | a setting used 8 times in the saved sets (8cfa4486) | -32.1 | -32.1 | -21.1 |
| 010 | a setting used 8 times in the saved sets (3a607da7) | -32.1 | -32.1 | -21.1 |
| 011 | a setting used 8 times in the saved sets (bd9d5080) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 012 | a setting used 7 times in the saved sets (fd865676) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 013 | a setting used 7 times in the saved sets (d5356de9) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 014 | a setting used 6 times in the saved sets (8ee22162) | -32.1 | -32.1 | -21.1 |
| 015 | a setting used 6 times in the saved sets (01890487) | -32.1 | -32.1 | -21.1 |
| 016 | a setting used 6 times in the saved sets (1ca9d758) | -32.1 | -32.1 | -21.1 |
| 017 | a setting used 6 times in the saved sets (e6823061) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 018 | a setting used 6 times in the saved sets (c714912d) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 019 | a setting used 6 times in the saved sets (c2d0b8bc) | -32.1 | -32.1 | -21.1 |
| 020 | a setting used 5 times in the saved sets (9510bf4f) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 021 | a setting used 5 times in the saved sets (9b52782b) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 022 | a setting used 4 times in the saved sets (73abdbb6) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 023 | a setting used 3 times in the saved sets (909c3d8d) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 024 | a setting used 3 times in the saved sets (1cd77730) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 025 | a setting used 2 times in the saved sets (c1aa4eb8) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 026 | a setting used 2 times in the saved sets (62a60530) | -32.1 | -32.1 | -21.1 |
| 027 | a setting used 2 times in the saved sets (9e7a2157) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 028 | a setting used 1 times in the saved sets (652bade4) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 029 | a setting used 1 times in the saved sets (a600e2fe) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 030 | a setting used 1 times in the saved sets (94dffc0d) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 031 | a setting used 1 times in the saved sets (23c610a8) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 032 | a setting used 1 times in the saved sets (54951888) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 033 | a setting used 1 times in the saved sets (94b7cf20) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 034 | a setting used 1 times in the saved sets (b1a344a5) | not keyed in the recording (it took a silent track of the stored name as its key) | | |
| 035 | a setting used 1 times in the saved sets (5fe94b81) | not keyed in the recording (it took a silent track of the stored name as its key) | | |

## EQ Eight: 28 of 28 takes scored, worst -112.2 dB, median -130.0 dB

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | as loaded | -141.9 | -142.0 | -144.5 |
| 001 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB | -130.2 | -132.4 | -122.2 |
| 002 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Filter Type A High Pass 48dB | -128.9 | -131.0 | -123.5 |
| 003 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Frequency A 31.7 Hz | -130.1 | -132.2 | -122.9 |
| 004 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Q A 0.22 | -130.6 | -133.1 | -122.9 |
| 005 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 2 Frequency A 31.7 Hz | -130.0 | -131.9 | -120.4 |
| 006 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 2 Q A 0.22 | -128.3 | -130.3 | -123.3 |
| 007 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 3 Frequency A 31.7 Hz | -126.0 | -126.9 | -119.9 |
| 008 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 4 Frequency A 31.7 Hz | -130.2 | -132.4 | -122.2 |
| 009 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 4 Gain A -10.5 dB | -131.1 | -132.7 | -122.9 |
| 010 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, Output -8.40 dB | -126.1 | -130.2 | -130.1 |
| 011 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, Scale -140 % | -126.5 | -129.1 | -124.5 |
| 012 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, Adaptive Q Off | -130.1 | -132.3 | -123.7 |
| 013 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Filter Type A High Pass 12dB | -130.6 | -134.0 | -128.7 |
| 014 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Frequency A 6.94 kHz | -132.7 | -134.5 | -125.4 |
| 015 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Q A 8.26 | -127.5 | -128.4 | -117.3 |
| 016 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 2 Frequency A 6.94 kHz | -130.9 | -132.8 | -122.9 |
| 017 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 2 Q A 8.26 | -130.6 | -132.8 | -122.2 |
| 018 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 3 Frequency A 6.94 kHz | -127.4 | -130.3 | -122.9 |
| 019 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 4 Frequency A 6.94 kHz | -130.2 | -132.4 | -122.2 |
| 020 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 4 Gain A 10.5 dB | -126.0 | -130.5 | -119.4 |
| 021 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, Output 8.40 dB | -130.0 | -131.9 | -117.3 |
| 022 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, Scale 140 % | -128.8 | -129.7 | -115.9 |
| 023 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Filter Type A Bell | -129.8 | -132.0 | -122.2 |
| 024 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Filter Type A Notch | -130.3 | -133.4 | -127.0 |
| 025 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Filter Type A High Shelf | -130.0 | -133.2 | -122.9 |
| 026 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Filter Type A Low Pass 12dB | -119.2 | -122.2 | -127.0 |
| 027 | 1 Gain A 9.00 dB, 2 Gain A -7.50 dB, 3 Gain A 6.00 dB, 1 Filter Type A Low Pass 48dB | -112.2 | -112.5 | -115.0 |

## EQ Eight bands: 46 of 46 takes scored, worst -92.2 dB, median -128.1 dB

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | as loaded | -141.9 | -142.0 | -144.5 |
| 001 | 3 Gain A 1.50 dB | -129.9 | -136.2 | -135.0 |
| 002 | 3 Gain A 3.00 dB | -130.6 | -136.3 | -135.0 |
| 003 | 3 Gain A 4.50 dB | -130.9 | -135.2 | -132.5 |
| 004 | 3 Gain A 6.00 dB | -132.0 | -136.4 | -132.5 |
| 005 | 3 Gain A 12.0 dB | -132.4 | -134.8 | -122.2 |
| 006 | 3 Gain A 15.0 dB | -130.7 | -132.3 | -118.5 |
| 007 | 3 Gain A -3.00 dB | -127.7 | -133.9 | -135.0 |
| 008 | 3 Gain A -12.0 dB | -126.1 | -131.5 | -133.6 |
| 009 | 3 Gain A 12.0 dB, 3 Q A 0.22 | -132.4 | -134.3 | -125.4 |
| 010 | 3 Gain A 12.0 dB, 3 Q A 3.79 | -110.4 | -110.7 | -103.9 |
| 011 | 3 Gain A 3.00 dB, 3 Q A 3.79 | -130.1 | -135.1 | -131.4 |
| 012 | 3 Gain A 12.0 dB, Adaptive Q Off | -132.9 | -135.3 | -125.4 |
| 013 | 3 Gain A 12.0 dB, 3 Frequency A 10.2 kHz | -127.0 | -135.1 | -127.6 |
| 014 | 3 Gain A 12.0 dB, 3 Frequency A 17.5 kHz | -125.1 | -135.3 | -116.5 |
| 015 | 3 Filter Type A Low Shelf, 3 Gain A 12.0 dB | -133.5 | -135.1 | -125.4 |
| 016 | 3 Filter Type A Low Shelf, 3 Gain A 12.0 dB, 3 Q A 1.34 | -133.9 | -135.6 | -126.3 |
| 017 | 3 Filter Type A Low Shelf, 3 Gain A -9.00 dB, 3 Q A 3.79 | -124.3 | -127.6 | -129.7 |
| 018 | 3 Filter Type A High Shelf, 3 Gain A 12.0 dB | -126.3 | -130.9 | -122.9 |
| 019 | 3 Filter Type A High Shelf, 3 Gain A 12.0 dB, 3 Q A 1.34 | -126.3 | -130.2 | -121.6 |
| 020 | 3 Filter Type A High Shelf, 3 Gain A -9.00 dB, 3 Q A 3.79 | -128.5 | -133.5 | -133.0 |
| 021 | 3 Filter Type A Low Shelf, 3 Gain A -9.00 dB | -124.7 | -129.6 | -132.5 |
| 022 | 3 Filter Type A Low Shelf, 3 Gain A 12.0 dB, 3 Q A 0.22 | -134.3 | -136.5 | -126.4 |
| 023 | 3 Filter Type A Low Shelf, 3 Gain A 12.0 dB, 3 Q A 8.26 | -133.1 | -134.4 | -123.7 |
| 024 | 3 Filter Type A Low Shelf, 3 Gain A 3.00 dB, 3 Q A 1.34 | -130.5 | -135.7 | -132.5 |
| 025 | 3 Filter Type A Low Shelf, 3 Gain A 12.0 dB, 3 Q A 1.34, Adaptive Q Off | -133.9 | -135.6 | -126.3 |
| 026 | 3 Filter Type A High Pass 12dB | -125.1 | -130.6 | -133.0 |
| 027 | 3 Filter Type A High Pass 12dB, 3 Q A 0.22 | -120.6 | -124.0 | -135.0 |
| 028 | 3 Filter Type A High Pass 12dB, 3 Q A 3.79 | -130.8 | -132.9 | -119.9 |
| 029 | 3 Filter Type A High Pass 48dB | -120.0 | -119.9 | -123.3 |
| 030 | 3 Filter Type A High Pass 48dB, 3 Q A 0.22 | -92.3 | -87.6 | -104.1 |
| 031 | 3 Filter Type A High Pass 48dB, 3 Q A 3.79 | -92.2 | -92.7 | -86.1 |
| 032 | 3 Filter Type A Low Pass 12dB | -129.1 | -133.8 | -133.6 |
| 033 | 3 Filter Type A Low Pass 12dB, 3 Q A 0.22 | -126.5 | -131.9 | -132.5 |
| 034 | 3 Filter Type A Low Pass 12dB, 3 Q A 3.79 | -131.5 | -132.8 | -119.6 |
| 035 | 3 Filter Type A Low Pass 48dB | -124.3 | -125.4 | -127.0 |
| 036 | 3 Filter Type A Low Pass 48dB, 3 Q A 0.22 | -95.5 | -95.5 | -103.9 |
| 037 | 3 Filter Type A Low Pass 48dB, 3 Q A 3.79 | -92.7 | -93.3 | -86.3 |
| 038 | 3 Filter Type A Notch | -125.7 | -131.3 | -132.1 |
| 039 | 3 Filter Type A Notch, 3 Q A 0.22 | -124.8 | -130.7 | -131.4 |
| 040 | 3 Filter Type A Notch, 3 Q A 3.79 | -125.8 | -129.8 | -129.5 |
| 041 | 3 Filter Type A High Pass 12dB, 3 Q A 1.34 | -127.6 | -130.8 | -127.6 |
| 042 | 3 Filter Type A High Pass 48dB, 3 Q A 1.34 | -95.2 | -94.7 | -97.3 |
| 043 | 3 Filter Type A High Pass 12dB, 3 Q A 3.79, Adaptive Q Off | -130.8 | -132.9 | -119.9 |
| 044 | 3 Filter Type A Low Pass 12dB, 3 Frequency A 10.2 kHz | -130.1 | -135.3 | -135.0 |
| 045 | 3 Filter Type A Low Pass 48dB, 3 Frequency A 10.2 kHz | -129.0 | -134.8 | -128.9 |

## EQ Eight in sets: 75 of 78 takes scored, worst -28.2 dB, median -126.3 dB; they cover 189 of the 225 devices in the saved sets

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | a setting used 20 times in the saved sets (843713bf) | -128.0 | -134.1 | -135.0 |
| 001 | a setting used 20 times in the saved sets (4b470b08) | no stand-in yet | | |
| 002 | a setting used 14 times in the saved sets (018f1b2d) | -126.4 | -129.6 | -125.9 |
| 003 | a setting used 14 times in the saved sets (1b659343) | no stand-in yet | | |
| 004 | a setting used 8 times in the saved sets (93ece2dd) | -127.2 | -130.9 | -127.6 |
| 005 | a setting used 6 times in the saved sets (8790cfe7) | -126.8 | -130.6 | -127.3 |
| 006 | a setting used 6 times in the saved sets (cc4c5ea3) | -126.3 | -129.0 | -125.4 |
| 007 | a setting used 6 times in the saved sets (46fb97ed) | -126.9 | -130.0 | -127.6 |
| 008 | a setting used 4 times in the saved sets (81a6c268) | -126.4 | -129.1 | -126.7 |
| 009 | a setting used 4 times in the saved sets (817e4cb5) | -126.7 | -130.1 | -127.6 |
| 010 | a setting used 4 times in the saved sets (e70af158) | -127.0 | -129.9 | -125.7 |
| 011 | a setting used 4 times in the saved sets (da032a71) | -126.9 | -130.6 | -127.3 |
| 012 | a setting used 3 times in the saved sets (b5f021df) | -126.2 | -129.0 | -126.2 |
| 013 | a setting used 3 times in the saved sets (e3042eea) | -126.9 | -132.4 | -131.9 |
| 014 | a setting used 3 times in the saved sets (ca60817d) | -126.8 | -129.1 | -125.9 |
| 015 | a setting used 2 times in the saved sets (a1d40a93) | -127.2 | -132.5 | -132.2 |
| 016 | a setting used 2 times in the saved sets (a637eca3) | -129.0 | -135.3 | -130.3 |
| 017 | a setting used 2 times in the saved sets (bd3eaa55) | -126.8 | -130.0 | -128.6 |
| 018 | a setting used 2 times in the saved sets (8f3acfb7) | -126.1 | -128.2 | -126.2 |
| 019 | a setting used 2 times in the saved sets (feba3b6d) | -126.4 | -128.7 | -126.4 |
| 020 | a setting used 2 times in the saved sets (f149b66d) | -124.9 | -126.3 | -122.9 |
| 021 | a setting used 2 times in the saved sets (e50aa571) | -125.8 | -128.1 | -123.5 |
| 022 | a setting used 2 times in the saved sets (71970541) | -125.6 | -127.8 | -126.4 |
| 023 | a setting used 2 times in the saved sets (ff5c10ff) | -126.4 | -129.4 | -126.2 |
| 024 | a setting used 2 times in the saved sets (a2476cb8) | -122.7 | -123.2 | -121.1 |
| 025 | a setting used 2 times in the saved sets (3e9350bc) | -141.9 | -142.0 | -144.5 |
| 026 | a setting used 2 times in the saved sets (d80f8a8a) | -126.3 | -129.0 | -125.4 |
| 027 | a setting used 2 times in the saved sets (9bd19050) | -126.2 | -128.9 | -124.5 |
| 028 | a setting used 2 times in the saved sets (db1a205b) | -125.6 | -128.3 | -128.9 |
| 029 | a setting used 2 times in the saved sets (90c3f543) | -126.6 | -128.9 | -125.7 |
| 030 | a setting used 2 times in the saved sets (a70a0b83) | -126.3 | -130.1 | -125.9 |
| 031 | a setting used 2 times in the saved sets (e1f783eb) | -127.5 | -131.7 | -128.2 |
| 032 | a setting used 2 times in the saved sets (359f12fe) | -126.6 | -129.1 | -126.4 |
| 033 | a setting used 2 times in the saved sets (cf3ed538) | -127.5 | -130.4 | -122.9 |
| 034 | a setting used 2 times in the saved sets (e329961f) | -126.0 | -128.7 | -123.9 |
| 035 | a setting used 2 times in the saved sets (dad42a77) | -125.8 | -129.0 | -122.4 |
| 036 | a setting used 2 times in the saved sets (cc8e8a2d) | -125.7 | -127.6 | -124.5 |
| 037 | a setting used 2 times in the saved sets (ef107461) | -126.1 | -128.4 | -126.4 |
| 038 | a setting used 2 times in the saved sets (094fb68e) | -126.8 | -130.6 | -127.3 |
| 039 | a setting used 2 times in the saved sets (0b2a16a7) | -126.1 | -128.3 | -126.4 |
| 040 | a setting used 2 times in the saved sets (9ab2abbc) | -126.4 | -130.3 | -129.3 |
| 041 | a setting used 2 times in the saved sets (d48160df) | -126.1 | -128.2 | -125.9 |
| 042 | a setting used 2 times in the saved sets (bd5bf7ca) | -126.1 | -128.4 | -126.4 |
| 043 | a setting used 2 times in the saved sets (e3949b4e) | -126.0 | -128.1 | -125.9 |
| 044 | a setting used 2 times in the saved sets (5a2768d5) | -127.5 | -132.5 | -131.6 |
| 045 | a setting used 2 times in the saved sets (12036f82) | -125.3 | -127.4 | -126.2 |
| 046 | a setting used 2 times in the saved sets (c7afe250) | -129.2 | -135.2 | -132.5 |
| 047 | a setting used 2 times in the saved sets (2c5e707c) | -127.6 | -131.5 | -129.3 |
| 048 | a setting used 2 times in the saved sets (a3a3cc66) | -123.5 | -124.6 | -123.3 |
| 049 | a setting used 2 times in the saved sets (079e09cc) | -125.5 | -127.4 | -123.5 |
| 050 | a setting used 2 times in the saved sets (084b3837) | -129.1 | -135.4 | -135.0 |
| 051 | a setting used 2 times in the saved sets (3a061adf) | -126.1 | -129.8 | -127.6 |
| 052 | a setting used 2 times in the saved sets (150f2812) | -126.6 | -129.8 | -126.7 |
| 053 | a setting used 2 times in the saved sets (b56d8260) | -127.0 | -130.2 | -127.6 |
| 054 | a setting used 2 times in the saved sets (3ab2bfbd) | -127.1 | -130.7 | -128.2 |
| 055 | a setting used 2 times in the saved sets (25189ec7) | -123.4 | -124.3 | -123.5 |
| 056 | a setting used 2 times in the saved sets (aef0fcaa) | -119.2 | -119.1 | -121.7 |
| 057 | a setting used 2 times in the saved sets (5a59d76d) | no stand-in yet | | |
| 058 | a setting used 1 times in the saved sets (dbec3d50) | -127.3 | -132.4 | -132.5 |
| 059 | a setting used 1 times in the saved sets (33372952) | -121.9 | -123.0 | -126.4 |
| 060 | a setting used 1 times in the saved sets (07ddcd19) | -120.0 | -119.8 | -118.1 |
| 061 | a setting used 1 times in the saved sets (152e75f1) | -126.3 | -129.0 | -125.1 |
| 062 | a setting used 1 times in the saved sets (a9490e21) | -124.6 | -125.9 | -121.6 |
| 063 | a setting used 1 times in the saved sets (2e89fd62) | -126.9 | -129.9 | -127.3 |
| 064 | a setting used 1 times in the saved sets (b6b23800) | -116.4 | -116.0 | -118.5 |
| 065 | a setting used 1 times in the saved sets (e1a4fdf2) | -129.7 | -135.5 | -135.0 |
| 066 | a setting used 1 times in the saved sets (10e61de7) | -122.8 | -123.4 | -122.6 |
| 067 | a setting used 1 times in the saved sets (3f377f88) | -45.0 | -62.6 | -40.8 |
| 068 | a setting used 1 times in the saved sets (a06d8e6c) | -28.2 | -32.1 | -28.6 |
| 069 | a setting used 1 times in the saved sets (0256cec3) | -125.9 | -129.5 | -127.3 |
| 070 | a setting used 1 times in the saved sets (fefc0560) | -127.8 | -131.3 | -127.0 |
| 071 | a setting used 1 times in the saved sets (5c4bde29) | -126.1 | -127.9 | -121.6 |
| 072 | a setting used 1 times in the saved sets (bee9f9d1) | -127.3 | -132.8 | -133.6 |
| 073 | a setting used 1 times in the saved sets (b6299dd5) | -118.8 | -119.2 | -122.9 |
| 074 | a setting used 1 times in the saved sets (cace77e8) | -125.7 | -128.0 | -124.9 |
| 075 | a setting used 1 times in the saved sets (e6c8150b) | -126.8 | -130.5 | -128.2 |
| 076 | a setting used 1 times in the saved sets (f29d4fbe) | -116.1 | -116.4 | -122.2 |
| 077 | a setting used 1 times in the saved sets (bd888831) | -125.9 | -127.9 | -125.9 |

## Saturator: 17 of 19 takes scored, worst -11.0 dB, median -12.5 dB

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | as loaded | -12.8 | -51.2 | -7.3 |
| 001 | Drive 7.2 dB | -12.5 | -47.0 | -0.1 |
| 002 | Drive -25 dB | -12.6 | -32.6 | -32.4 |
| 003 | Drive 7.2 dB, Type Soft Sine | -12.0 | -43.4 | 3.1 |
| 004 | Drive 7.2 dB, Color On Off | -12.5 | -47.0 | -0.1 |
| 005 | Drive 7.2 dB, Output -31 dB | -12.5 | -26.8 | -30.9 |
| 006 | Drive 7.2 dB, Dry/Wet 15 % | -23.5 | -59.3 | -16.6 |
| 007 | Drive 7.2 dB, Post Clip Mode Soft Clip | -12.4 | -46.5 | -0.1 |
| 008 | Drive 7.2 dB, Pre Dc Filter On | -11.8 | -43.4 | -0.1 |
| 009 | Drive 25 dB | -11.0 | -24.8 | 6.0 |
| 010 | Drive 7.2 dB, Type Bass Shaper | no stand-in yet | | |
| 011 | Drive 7.2 dB, Output -5.4 dB | -12.5 | -48.2 | -5.5 |
| 012 | Drive 7.2 dB, Dry/Wet 85 % | -13.1 | -48.3 | -1.5 |
| 013 | Drive 7.2 dB, Post Clip Mode Hard Clip | -12.5 | -47.0 | -0.1 |
| 014 | Drive 7.2 dB, Type Medium Curve | -11.5 | -39.0 | 5.4 |
| 015 | Drive 7.2 dB, Type Hard Curve | -11.2 | -28.2 | 5.7 |
| 016 | Drive 7.2 dB, Type Sinoid Fold | -11.9 | -43.0 | 3.1 |
| 017 | Drive 7.2 dB, Type Digital Clip | -12.6 | -46.0 | -0.1 |
| 018 | Drive 7.2 dB, Type Waveshaper | no stand-in yet | | |

## Saturator curves: 10 of 15 takes scored, worst -60.8 dB, median -110.9 dB

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 4, PreDrive -12 | -109.4 | -112.4 | -110.5 |
| 001 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 4, PreDrive 0 | -112.3 | -114.5 | -109.7 |
| 002 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 4, PreDrive 7.2 | -114.9 | -116.9 | -108.8 |
| 003 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 4, PreDrive 15 | -114.6 | -116.3 | -104.9 |
| 004 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 4, PreDrive 25 | -115.5 | -120.7 | -101.5 |
| 005 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 0, PreDrive -12 | -119.9 | -126.2 | -140.3 |
| 006 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 0, PreDrive 0 | -98.1 | -105.0 | -60.6 |
| 007 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 0, PreDrive 7.2 | -62.4 | -63.0 | -54.1 |
| 008 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 0, PreDrive 15 | -60.8 | -64.0 | -54.1 |
| 009 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 0, PreDrive 25 | -62.5 | -64.5 | -54.1 |
| 010 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 2, PreDrive -12 | no stand-in yet | | |
| 011 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 2, PreDrive 0 | no stand-in yet | | |
| 012 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 2, PreDrive 7.2 | no stand-in yet | | |
| 013 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 2, PreDrive 15 | no stand-in yet | | |
| 014 | ColorOn False, PreDcFilter False, Oversampling False, PostClip 0, PostDrive 0, DryWet 1, BaseDrive 0, ColorDepth 0, Type 2, PreDrive 25 | no stand-in yet | | |

## Saturator in sets: 22 of 33 takes scored, worst -12.4 dB, median -17.7 dB; they cover 113 of the 157 devices in the saved sets

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | a setting used 29 times in the saved sets (e4db0bea) | -12.5 | -49.1 | -1.6 |
| 001 | a setting used 21 times in the saved sets (896ef1b8) | -98.1 | -105.0 | -60.6 |
| 002 | a setting used 20 times in the saved sets (ce273a0d) | no stand-in yet | | |
| 003 | a setting used 18 times in the saved sets (09ce5075) | -12.6 | -50.4 | -3.5 |
| 004 | a setting used 8 times in the saved sets (aade92a6) | -12.4 | -48.0 | -0.6 |
| 005 | a setting used 6 times in the saved sets (52e2ea99) | -12.8 | -50.6 | -4.3 |
| 006 | a setting used 6 times in the saved sets (8e641384) | no stand-in yet | | |
| 007 | a setting used 4 times in the saved sets (5c37fc6b) | -12.8 | -50.9 | -5.6 |
| 008 | a setting used 4 times in the saved sets (d66d7193) | -48.3 | -48.0 | -44.9 |
| 009 | a setting used 3 times in the saved sets (96561fd6) | no stand-in yet | | |
| 010 | a setting used 3 times in the saved sets (d3b79930) | no stand-in yet | | |
| 011 | a setting used 2 times in the saved sets (d8afa48e) | no stand-in yet | | |
| 012 | a setting used 2 times in the saved sets (84712070) | no stand-in yet | | |
| 013 | a setting used 2 times in the saved sets (119553ee) | -12.8 | -51.0 | -5.3 |
| 014 | a setting used 2 times in the saved sets (f25d5d26) | no stand-in yet | | |
| 015 | a setting used 2 times in the saved sets (3645e499) | -63.3 | -63.2 | -66.4 |
| 016 | a setting used 2 times in the saved sets (60597a1d) | -55.1 | -54.9 | -56.9 |
| 017 | a setting used 2 times in the saved sets (c8fd3e62) | no stand-in yet | | |
| 018 | a setting used 2 times in the saved sets (67ad288f) | -12.8 | -51.2 | -7.3 |
| 019 | a setting used 2 times in the saved sets (31cd0bb4) | -12.8 | -49.7 | -3.3 |
| 020 | a setting used 2 times in the saved sets (27c40b2d) | -18.1 | -55.1 | -10.2 |
| 021 | a setting used 2 times in the saved sets (7eeb669a) | no stand-in yet | | |
| 022 | a setting used 2 times in the saved sets (905d60ff) | -48.4 | -48.2 | -49.9 |
| 023 | a setting used 2 times in the saved sets (bbb409ae) | -59.6 | -59.4 | -60.8 |
| 024 | a setting used 1 times in the saved sets (954e57a3) | -12.8 | -50.8 | -5.3 |
| 025 | a setting used 1 times in the saved sets (0e8c30ad) | no stand-in yet | | |
| 026 | a setting used 1 times in the saved sets (11d6b22b) | -49.3 | -49.0 | -50.8 |
| 027 | a setting used 1 times in the saved sets (0b898a50) | -46.3 | -46.1 | -46.7 |
| 028 | a setting used 1 times in the saved sets (94cc6d1a) | no stand-in yet | | |
| 029 | a setting used 1 times in the saved sets (f054c511) | -59.3 | -59.2 | -62.2 |
| 030 | a setting used 1 times in the saved sets (5ed5fa80) | -12.5 | -48.8 | -1.3 |
| 031 | a setting used 1 times in the saved sets (e9139a37) | -17.4 | -55.3 | -10.3 |
| 032 | a setting used 1 times in the saved sets (9eb3ecc1) | -51.9 | -51.7 | -52.8 |

## Simpler in sets: 12 of 16 takes scored, worst -20.8 dB, median -39.9 dB; they cover 16 of the 25 devices in the saved sets

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | a setting used 4 times in the saved sets (e2681744) | no stand-in yet | | |
| 001 | a setting used 2 times in the saved sets (08df4676) | -39.9 | -48.1 | -5.9 |
| 002 | a setting used 2 times in the saved sets (c89618a9) | -39.9 | -48.1 | -5.9 |
| 003 | a setting used 2 times in the saved sets (7029ea71) | -38.8 | -47.2 | -4.2 |
| 004 | a setting used 2 times in the saved sets (1f6c0fe1) | no stand-in yet | | |
| 005 | a setting used 2 times in the saved sets (5ccb67f1) | -23.7 | -26.3 | -2.3 |
| 006 | a setting used 2 times in the saved sets (e23f3b53) | no stand-in yet | | |
| 007 | a setting used 1 times in the saved sets (763d496a) | -39.9 | -48.1 | -5.9 |
| 008 | a setting used 1 times in the saved sets (6c1bb631) | -20.8 | -25.3 | -1.0 |
| 009 | a setting used 1 times in the saved sets (ebe23925) | -39.9 | -48.1 | -5.9 |
| 010 | a setting used 1 times in the saved sets (6732344d) | -39.9 | -48.1 | -5.9 |
| 011 | a setting used 1 times in the saved sets (7fe317f8) | -39.9 | -48.1 | -5.9 |
| 012 | a setting used 1 times in the saved sets (f02a7a56) | -25.3 | -27.8 | -7.3 |
| 013 | a setting used 1 times in the saved sets (8b360930) | -39.9 | -48.1 | -5.9 |
| 014 | a setting used 1 times in the saved sets (97efc31f) | -39.9 | -48.1 | -5.9 |
| 015 | a setting used 1 times in the saved sets (86e93977) | no stand-in yet | | |

## Simpler shape: 9 of 12 takes scored, worst -34.8 dB, median -38.2 dB

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | VolumeAndPan/VolumeVelScale 0.1825 | -38.8 | -47.2 | -3.8 |
| 001 | VolumeAndPan/VolumeVelScale 0.35 | -37.7 | -46.2 | -1.7 |
| 002 | VolumeAndPan/VolumeVelScale 1 | -34.8 | -43.5 | 3.7 |
| 003 | VolumeAndPan/Volume -12 | -39.9 | -48.1 | -17.9 |
| 004 | VolumeAndPan/Volume 6 | -37.7 | -45.9 | -2.2 |
| 005 | VolumeAndPan/OneShotEnvelope/FadeInTime 6.86 | -39.9 | -49.0 | -5.9 |
| 006 | VolumeAndPan/OneShotEnvelope/FadeInTime 50 | -38.2 | -53.4 | -5.9 |
| 007 | VolumeAndPan/OneShotEnvelope/FadeOutTime 50 | -39.9 | -48.1 | -5.9 |
| 008 | Player/MultiSampleMap/SampleParts/MultiSamplePart/SampleStart 490 | -36.6 | -45.6 | -1.0 |
| 009 | Globals/PlaybackMode 0 | no stand-in yet | | |
| 010 | VolumeAndPan/OneShotEnvelope/SustainMode 1 | no stand-in yet | | |
| 011 | Globals/PlaybackMode 0, VolumeAndPan/VolumeVelScale 0.35, VolumeAndPan/Volume -12 | no stand-in yet | | |

## Utility: 16 of 16 takes scored, worst -46.8 dB, median -138.9 dB

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | as loaded | -141.9 | -142.0 | -144.5 |
| 001 | Output -26.4 dB | -46.8 | -46.8 | -75.6 |
| 002 | Stereo Width 9.0 % | -139.1 | -141.3 | -139.6 |
| 003 | Balance 35L | -112.0 | -112.1 | -112.0 |
| 004 | Mono On | -138.7 | -141.1 | -141.0 |
| 005 | Bass Mono On | -138.3 | -140.4 | -135.0 |
| 006 | Bass Freq 70.6 Hz | -141.9 | -142.0 | -144.5 |
| 007 | Channel Mode Left | -141.9 | -142.0 | -144.5 |
| 008 | Left Inv On | -141.9 | -142.0 | -144.5 |
| 009 | DC Filter On | -127.8 | -131.8 | -129.9 |
| 010 | Output 24.5 dB | -125.3 | -131.7 | -118.9 |
| 011 | Stereo Width 289 % | -135.3 | -139.6 | -132.5 |
| 012 | Balance 35R | -112.0 | -112.1 | -112.0 |
| 013 | Bass Freq 354 Hz | -141.9 | -142.0 | -144.5 |
| 014 | Channel Mode Right | -141.9 | -142.0 | -144.5 |
| 015 | Channel Mode Swap | -141.9 | -142.0 | -144.5 |

## Utility bass mono: 8 of 8 takes scored, worst -46.8 dB, median -129.4 dB

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | as loaded | -141.9 | -142.0 | -144.5 |
| 001 | Bass Mono On | -138.3 | -140.4 | -135.0 |
| 002 | Bass Mono On, Bass Freq 70.6 Hz | -91.7 | -91.3 | -86.5 |
| 003 | Bass Mono On, Stereo Width 9.0 % | -139.0 | -141.2 | -138.5 |
| 004 | Bass Mono On, Output -26.4 dB | -46.8 | -46.8 | -75.6 |
| 005 | Bass Mono On, Bass Freq 354 Hz | -104.3 | -103.8 | -98.7 |
| 006 | Bass Mono On, Stereo Width 289 % | -133.6 | -136.2 | -127.7 |
| 007 | Bass Mono On, Output 24.5 dB | -125.3 | -131.4 | -114.1 |

## Utility in sets: 12 of 12 takes scored, worst -122.9 dB, median -132.1 dB; they cover 44 of the 44 devices in the saved sets

| Take | Changed from the device as loaded | Left over (dB) | Below 4 kHz (dB) | Peak (dBFS) |
|---|---|---|---|---|
| 000 | a setting used 19 times in the saved sets (49e9e37e) | -131.0 | -135.7 | -135.0 |
| 001 | a setting used 6 times in the saved sets (715945c0) | -133.3 | -136.3 | -135.0 |
| 002 | a setting used 3 times in the saved sets (50230886) | -141.8 | -141.9 | -144.5 |
| 003 | a setting used 2 times in the saved sets (8a0660cd) | -130.6 | -135.3 | -135.0 |
| 004 | a setting used 2 times in the saved sets (b8eec513) | -130.4 | -135.6 | -135.0 |
| 005 | a setting used 2 times in the saved sets (572de325) | -141.8 | -141.9 | -144.5 |
| 006 | a setting used 2 times in the saved sets (6cfbe815) | -137.9 | -140.9 | -136.5 |
| 007 | a setting used 2 times in the saved sets (cce7722f) | -130.6 | -135.3 | -133.6 |
| 008 | a setting used 2 times in the saved sets (b2ac3d2e) | -130.6 | -135.3 | -135.0 |
| 009 | a setting used 2 times in the saved sets (80d230f7) | -133.7 | -139.7 | -138.5 |
| 010 | a setting used 1 times in the saved sets (8673acdb) | -122.9 | -129.1 | -141.0 |
| 011 | a setting used 1 times in the saved sets (8f5b76b0) | -133.4 | -139.7 | -138.5 |
