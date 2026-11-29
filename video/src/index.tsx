import React from "react";
import { Composition, registerRoot } from "remotion";
import { T } from "./theme";
import { Video } from "./Video";

const Root: React.FC = () => (
  <Composition id="Launch" component={Video} width={1920} height={1080} fps={T.fps} durationInFrames={T.total} />
);

registerRoot(Root);
