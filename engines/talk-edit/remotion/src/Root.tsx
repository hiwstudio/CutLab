import { Composition } from "remotion";
import { TalkEdit, Props } from "./TalkEdit";

// Real props come from <project>/edit.json via `talkedit.py render` (--props).
// This default only keeps Studio openable without a project.
const sample: Props = {
  base: "talk-cut.mp4",
  edit: {
    durationFrames: 90, fps: 30, width: 1080, height: 1920,
    words: [{ w: "Talk", s: 0.2, e: 0.6 }, { w: "edit", s: 0.6, e: 1.0, hl: true, br: true }],
    zooms: [], overlays: [{ t: "kicker", s: 0, e: 3, text: "TALK EDIT" }], sfx: [],
  },
};

export const Root = () => (
  <Composition
    id="TalkEdit"
    component={TalkEdit}
    durationInFrames={90}
    fps={30}
    width={1080}
    height={1920}
    defaultProps={sample}
    calculateMetadata={({ props }) => ({
      durationInFrames: props.edit.durationFrames,
      fps: props.edit.fps ?? 30,
      width: props.edit.width ?? 1080,
      height: props.edit.height ?? 1920,
    })}
  />
);
