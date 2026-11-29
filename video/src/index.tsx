import React from "react";
import { Composition, Still, registerRoot } from "remotion";
import { T } from "./theme";
import { Thumbnail } from "./Thumbnail";
import { Video } from "./Video";

const Root: React.FC = () => (
  <>
    <Composition id="Launch" component={Video} width={1920} height={1080} fps={T.fps} durationInFrames={T.total} />
    <Still id="Thumbnail" component={Thumbnail} width={1280} height={720} />
  </>
);

registerRoot(Root);
