// The gallery, live viewer and playground all read the same measured bundles.
export function propsFromIndex(index) {
  return index.slots.filter((slot) => slot.status === 'built').map((slot) => {
    const [width, height, depth] = slot.geometry.size_m;
    return {
      id: slot.id,
      title: slot.title,
      maker: slot.handle,
      licence: slot.licence,
      tris: slot.geometry.triangles,
      mats: slot.geometry.materials,
      size_m: slot.geometry.size_m,
      size: [width, depth, height].map((v) => v.toFixed(2) + 'm').join(' × '),
      gltfMb: (slot.files.part_gltf.bytes / 1048576).toFixed(2) + ' MiB',
      sheet: slot.sheet,
      thumb: slot.thumb,
    };
  });
}

// Desk credits and links can arrive separately from a Pages release. Never let
// an older list of models, older dimensions or a stale remote GLB override it.
export function sceneCatalog(props, desk, baseURL) {
  const credits = new Map((desk?.pieces ?? []).map((p) => [p.item_id, p]));
  return {
    project: desk?.project ?? { slug: 'kit-rooftop', title: 'Rooftop Prop Kit' },
    pieces: props.map((p) => {
      const credit = credits.get(p.id);
      return {
        item_id: p.id,
        title: p.title,
        maker: credit?.maker ?? p.maker,
        makers: credit?.makers,
        licence: p.licence,
        size_m: p.size_m,
        triangles: p.tris,
        piece_url: credit?.piece_url ?? 'https://loopfunder.com/help-build/kit-rooftop/piece/' + p.id,
        thumbnail_url: p.thumb ? new URL(p.thumb, baseURL).href : undefined,
        files: { gltf: { url: new URL('./parts/' + p.id + '/part.gltf', baseURL).href } },
      };
    }),
  };
}

// Look over the lower front rows, and leave room for the viewer's maker label.
// Project the rotated half-extents onto the camera axes before fitting them.
export function propCamera(piece, placement, aspect) {
  const [w, h, d] = piece.size_m;
  const [x, y, z] = placement.position;
  const elevation = 35;
  const turn = 16;
  const fov = 39;
  const deg = Math.PI / 180;
  const a = turn * deg;
  const b = elevation * deg;
  const halfWidth = (w * Math.cos(a) + d * Math.sin(a)) / 2;
  const halfDepth = (d * Math.cos(a) + w * Math.sin(a)) / 2;
  const halfHeight = h / 2 * Math.cos(b) + halfDepth * Math.sin(b);
  const front = halfDepth * Math.cos(b) + h / 2 * Math.sin(b);
  const fill = Math.max(halfHeight, halfWidth / aspect);
  return {
    target: [x, y + h / 2, z],
    azimuth: turn + placement.rotationY / deg,
    elevation,
    distance: front + 1.15 * fill / Math.tan(fov * deg / 2),
    fov,
  };
}
