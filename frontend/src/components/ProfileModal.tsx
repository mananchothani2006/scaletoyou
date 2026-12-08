import React, { useState } from "react";
import { Activity, Check, Plus, Trash2, User, X } from "lucide-react";
import {
  activateProfile,
  calibrateProfileVoice,
  createProfileManual,
  deleteProfile,
} from "../api";
import { recordMicWav } from "../audio/recorder";
import type { TuningPreset, VocalProfile } from "../types";

const VOICE_PRESETS = [
  { label: "Bass (E2–E3)", low: 40, median: 46, high: 52 },
  { label: "Baritone (G2–G3)", low: 43, median: 50, high: 57 },
  { label: "Tenor (C3–C4)", low: 48, median: 55, high: 62 },
  { label: "Alto (F3–F4)", low: 53, median: 60, high: 67 },
  { label: "Soprano (C4–C5)", low: 60, median: 67, high: 74 },
];

interface ProfileModalProps {
  open: boolean;
  onClose: () => void;
  profiles: VocalProfile[];
  activeProfileId: string | null;
  tunings: TuningPreset[];
  onProfilesChanged: (newActiveId?: string) => Promise<void>;
}

export const ProfileModal: React.FC<ProfileModalProps> = ({
  open,
  onClose,
  profiles,
  activeProfileId,
  tunings,
  onProfilesChanged,
}) => {
  const [name, setName] = useState("");
  const [tuningId, setTuningId] = useState("standard_e");
  const [presetIdx, setPresetIdx] = useState(1); // Baritone default
  const [recording, setRecording] = useState(false);
  const [countdown, setCountdown] = useState(0);
  const [recalibratingId, setRecalibratingId] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  if (!open) return null;

  const handleVoiceSetup = async (targetProfile?: VocalProfile) => {
    setErrorMsg(null);
    setStatusMsg(null);
    const profileName = targetProfile ? targetProfile.name : name.trim() || "My Voice";
    const chosenTuning = targetProfile ? targetProfile.preferred_tuning_id : tuningId;

    setRecording(true);
    setRecalibratingId(targetProfile?.id ?? null);
    setCountdown(8);
    try {
      const wav = await recordMicWav(8, (el) =>
        setCountdown(Math.max(0, Math.ceil(8 - el)))
      );
      const res = await calibrateProfileVoice(wav, {
        name: profileName,
        preferredTuningId: chosenTuning,
        profileId: targetProfile?.id,
      });
      setStatusMsg(
        `Saved "${res.profile.name}" — comfort center ${res.profile.median_note} (${res.profile.low_note}–${res.profile.high_note}).`
      );
      setName("");
      await onProfilesChanged(res.profile.id);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Voice calibration failed");
    } finally {
      setRecording(false);
      setRecalibratingId(null);
      setCountdown(0);
    }
  };

  const handleManualCreate = async () => {
    setErrorMsg(null);
    setStatusMsg(null);
    const preset = VOICE_PRESETS[presetIdx];
    try {
      const created = await createProfileManual({
        name: name.trim() || preset.label.split(" ")[0],
        median_midi: preset.median,
        low_midi: preset.low,
        high_midi: preset.high,
        preferred_tuning_id: tuningId,
      });
      setStatusMsg(
        `Created "${created.name}" (${created.low_note}–${created.high_note}).`
      );
      setName("");
      await onProfilesChanged(created.id);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : "Could not create profile");
    }
  };

  const handleActivate = async (id: string) => {
    await activateProfile(id);
    await onProfilesChanged(id);
  };

  const handleDelete = async (id: string) => {
    await deleteProfile(id);
    await onProfilesChanged();
  };

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal-card" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <div className="panel-title">
            <User size={18} />
            <span>Vocal Range Profiles</span>
          </div>
          <button className="btn btn-ghost btn-sm" onClick={onClose}>
            <X size={16} />
          </button>
        </div>

        <p className="modal-desc">
          Save one or more singer profiles so every song automatically scales to the active
          singer&apos;s natural comfort range and updates guitar chords to match.
        </p>

        {errorMsg && <div className="error-banner">{errorMsg}</div>}
        {statusMsg && <div className="calib-toast">{statusMsg}</div>}

        {/* Existing Profiles */}
        {profiles.length > 0 && (
          <div className="profile-list">
            {profiles.map((p) => (
              <div
                key={p.id}
                className={`profile-row ${p.id === activeProfileId ? "active" : ""}`}
              >
                <div className="profile-info">
                  <strong>
                    {p.name}
                    {p.id === activeProfileId && (
                      <span className="active-tag">Active</span>
                    )}
                  </strong>
                  <span>
                    Center: <b>{p.median_note}</b> · Range: {p.low_note}–{p.high_note}
                  </span>
                </div>
                <div className="profile-actions">
                  {p.id !== activeProfileId && (
                    <button
                      className="btn btn-sm btn-active"
                      onClick={() => void handleActivate(p.id)}
                    >
                      <Check size={14} />
                      <span>Use</span>
                    </button>
                  )}
                  <button
                    className="btn btn-sm btn-ghost"
                    disabled={recording}
                    onClick={() => void handleVoiceSetup(p)}
                    title="Re-record 8s voice sample to update this profile's vocal range"
                  >
                    <Activity size={14} />
                    <span>
                      {recording && recalibratingId === p.id
                        ? `Sing... ${countdown}s`
                        : "Re-calibrate"}
                    </span>
                  </button>
                  <button
                    className="btn btn-sm btn-ghost"
                    onClick={() => void handleDelete(p.id)}
                    title="Delete profile"
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Create New Profile */}
        <div className="profile-create-box">
          <h3>
            <Plus size={15} /> Create New Singer Profile
          </h3>
          <div className="guitar-controls">
            <label className="field">
              <span>Profile Name</span>
              <input
                type="text"
                placeholder="e.g. Manan, Aditi..."
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </label>
            <label className="field">
              <span>Default Guitar Tuning</span>
              <select value={tuningId} onChange={(e) => setTuningId(e.target.value)}>
                {tunings.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="profile-create-actions">
            <button
              className={`btn ${recording && !recalibratingId ? "btn-recording" : "btn-primary"}`}
              disabled={recording}
              onClick={() => void handleVoiceSetup()}
            >
              <Activity size={15} />
              <span>
                {recording && !recalibratingId
                  ? `Sing or hum comfortably... ${countdown}s`
                  : "Record 8s Voice Profile (Recommended)"}
              </span>
            </button>

            <div className="manual-preset-row">
              <select
                value={presetIdx}
                onChange={(e) => setPresetIdx(parseInt(e.target.value, 10))}
              >
                {VOICE_PRESETS.map((vp, idx) => (
                  <option key={vp.label} value={idx}>
                    Preset: {vp.label}
                  </option>
                ))}
              </select>
              <button
                className="btn btn-secondary btn-sm"
                disabled={recording}
                onClick={() => void handleManualCreate()}
              >
                Save Preset
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
