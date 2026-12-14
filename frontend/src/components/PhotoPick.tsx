import Icon from "./Icon";

interface Props {
  id: string;
  label: string;              // what the photo is for
  hint?: string;
  disabled?: boolean;
  onPick: (f: File) => void;
}

/**
 * A photo from the camera OR from the phone's photos. Two inputs on purpose: `capture` opens the camera
 * directly but hides the photo library, and without it some Android pickers show only the library.
 * Computers get the file picker alone (see .pp-camera in styles.css).
 */
export default function PhotoPick({ id, label, hint, disabled, onPick }: Props) {
  const input = (inputId: string, camera: boolean) => (
    <input id={inputId} type="file" accept="image/*" capture={camera ? "environment" : undefined} disabled={disabled}
           onChange={(e) => {
             const f = e.target.files?.[0];
             e.target.value = "";                      // so the same photo can be picked again
             if (f) onPick(f);
           }} />
  );
  return (
    <div className={"pp" + (disabled ? " disabled" : "")} role="group" aria-label={label}>
      <div className="pp-label">{label}{hint && <small>{hint}</small>}</div>
      <div className="pp-row">
        <label className="photo-pick pp-camera" htmlFor={id + "-camera"}><Icon name="camera" size={18} /><span>Take photo</span>{input(id + "-camera", true)}</label>
        <label className="photo-pick" htmlFor={id}><Icon name="image" size={18} /><span>Choose photo</span>{input(id, false)}</label>
      </div>
    </div>
  );
}
