import { AbsoluteFill, Img } from "remotion";
import { slideLayers, slideTransform, type PictureRef } from "./pictures";

type Props = { slides: PictureRef[]; cuts: number[]; duration: number; t: number };

/** The project's pictures filling the frame, one after another, each pushing in slowly. */
export const Slideshow = ({ slides, cuts, duration, t }: Props) => (
  <AbsoluteFill style={{ backgroundColor: "#000", overflow: "hidden" }}>
    {slideLayers(cuts, slides.length, duration, t).map((l) => (
      <AbsoluteFill key={l.cut} style={{ opacity: l.opacity }}>
        <Img src={slides[l.picture].src} style={{ width: "100%", height: "100%", objectFit: "cover", transform: slideTransform(l) }} />
      </AbsoluteFill>
    ))}
  </AbsoluteFill>
);
