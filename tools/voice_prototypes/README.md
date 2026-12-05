Prototypes of two new kinds of Fasih voice (December 2026), not part of the add-on.

- Method 1 (DDSP): a small convolutional network predicts F0, voicing and two spectral envelopes (80 mel bands, harmonic and noise) for each 5 ms frame; a fixed signal-processing synthesizer (dsp.py: harmonics plus noise, minimum-phase filtering in the STFT domain, no learned parameters) makes the waveform. Trained on the waveform itself (multi-resolution STFT loss) with guidance from WORLD envelopes (train_ddsp.py).
- Method 2 (DNN + WORLD): the same network predicts the compact voices' WORLD parameters (40 mel-cepstra, log F0, voicing, 7 band aperiodicities) in place of the HMM decision trees (train_dnn.py).

Data: prep.sh runs Fasih's compact pipeline up to features and state alignment; build_ds.py turns the aligned full-context labels into frame inputs. Results of the first run (3,000 Aseel recordings, 3.6 hours, a few hours of 2-core CPU training): see the session report; both are intelligible but well below the compact voice.
