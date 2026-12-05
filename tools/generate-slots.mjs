#!/usr/bin/env node
// Generates the 40 curated rooftop prop slot specifications under desk/items/r001.json..r040.json.
import { writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = dirname(dirname(fileURLToPath(import.meta.url)));
const ITEMS_DIR = join(ROOT, 'desk', 'items');
mkdirSync(ITEMS_DIR, { recursive: true });

const ALL_MATERIALS = [
  'weathered_cedar',
  'galvanized_steel',
  'aged_red_brick',
  'cast_iron_dark',
  'limestone_coping',
  'oxidized_copper',
  'roof_membrane_slate',
  'brushed_aluminum',
  'terracotta_clay',
  'dark_soil_foliage',
  'frosted_skylight_glass',
  'warm_lantern_glow',
];

// Each slot: [id, title, tier, bounds [wx, wy_depth, hz], tris [min, max], summary, anchor (optional)]
const SLOTS = [
  ['r001', 'Cedar & Iron Roof Water Tank', 'hero', [3.0, 3.0, 5.0], [3500, 26000],
    'Classic urban staved cedar barrel water tank on braced cast-iron trestle legs with conical copper cap, tensioned iron hoops, overflow pipe, and caged access ladder.',
    { x: -3.8, y: 2.2, z: 0.0, yaw_deg: 18 }],
  ['r002', 'Galvanized HVAC Air Handler Unit', 'hero', [2.8, 2.0, 2.1], [3500, 24000],
    'Commercial rooftop air handler unit with louvered intake plenum, twin exhaust fan shrouds with visible blades, insulated roof-curb ducts, vibration rails, and electrical conduit.',
    { x: -2.8, y: -1.6, z: 0.0, yaw_deg: 8 }],
  ['r003', 'Aged Brick Chimney & Vent Stack', 'hero', [2.0, 1.7, 3.6], [3000, 22000],
    'Corbeled aged red brick chimney stack with honed limestone crown, twin terracotta chimney pots, copper counter-flashing skirt, and braced galvanized turbine vent.',
    { x: -0.5, y: 3.0, z: 0.0, yaw_deg: 5 }],
  ['r004', 'Cedar & Steel Rooftop Planter Box', 'standard', [2.5, 1.2, 1.8], [3000, 22000],
    'Slatted weathered cedar architectural planter with riveted dark cast-iron corner brackets, limestone plinth feet, layered evergreen foliage and ornamental grasses, and integrated path sconce.',
    { x: 2.4, y: -2.0, z: 0.0, yaw_deg: -22 }],
  ['r005', 'Stair Bulkhead & Skylight Penthouse', 'hero', [3.6, 2.8, 3.4], [3500, 26000],
    'Roof access stair bulkhead with brick dado, corrugated galvanized cladding, heavy paneled iron service door with lever hardware, hooded bulkhead lantern, and sloped frosted skylight clerestory.',
    { x: 2.8, y: 1.8, z: 0.0, yaw_deg: -12 }],
  ['r006', 'Parabolic Satellite Dish Mount', 'standard', [1.8, 1.8, 2.2], [2500, 18000],
    'Perforated brushed aluminum rooftop dish on ballast-weighted cast-iron tripod mast with LNB feed horn and coaxial conduit.'],
  ['r007', 'Cast-Iron String Light Stanchion', 'starter', [0.8, 0.8, 3.0], [1800, 14000],
    'Heavy cast-iron terrace light post on limestone plinth with cross-arm brackets, tension guy eyelet, and warm tungsten globe lantern.'],
  ['r008', 'Slatted Cedar Rooftop Deck Chair', 'starter', [1.0, 1.1, 1.0], [2000, 14000],
    'Low-slung architectural cedar lounge chair with cast-iron sled runners and angled slatted backrest.'],
  ['r009', 'Cedar & Louver Solar Pergola Canopy', 'hero', [4.2, 3.4, 3.0], [3500, 25000],
    'Open steel-and-cedar rooftop pergola with angled brushed-aluminum sun louvers and limestone column bases.'],
  ['r010', 'Galvanized Fire Escape Roof Hatch', 'starter', [1.5, 1.5, 0.9], [2000, 15000],
    'Counterbalanced hinged galvanized steel roof access hatch with cast-iron curb flange, grab rail, and latch hasp.'],
  ['r011', 'Spun Aluminum Mushroom Exhaust Fan', 'starter', [1.2, 1.2, 1.1], [2000, 15000],
    'Centrifugal rooftop kitchen exhaust cowl on an insulated galvanized curb with bird-screen intake louvers.'],
  ['r012', 'Weatherproof Conduit Junction Box', 'starter', [0.9, 0.7, 1.4], [1800, 12000],
    'Stanchion-mounted cast-iron NEMA electrical disconnect enclosure with twin brushed-aluminum rigid conduit risers.'],
  ['r013', 'Copper Lightning Rod Arrestor Mast', 'starter', [0.8, 0.8, 2.8], [1800, 12000],
    'Oxidized copper air-terminal spire on a limestone base block with braided grounding strap and standoffs.'],
  ['r014', 'Steel Crossover Catwalk Bridge', 'standard', [2.6, 1.2, 1.5], [2500, 18000],
    'Galvanized steel rooftop pipe-crossover stairs with diamond-tread landing and tubular iron handrails.'],
  ['r015', 'Cedar & Iron Bistro Rooftop Table', 'starter', [1.2, 1.2, 0.9], [1800, 14000],
    'Square weathered cedar plank table on cast-iron pedestal base sized for rooftop terrace seating.'],
  ['r016', 'Red Iron Rooftop Fire Standpipe', 'starter', [0.9, 0.9, 1.3], [2000, 14000],
    'Dual-outlet cast-iron fire hose standpipe header with brass/copper caps and valve wheel.'],
  ['r017', 'Weathered Timber Parapet Bench', 'starter', [2.2, 0.8, 0.7], [1800, 14000],
    'Architectural slatted cedar bench cantilevered on cast-iron leg brackets with limestone foot pads.'],
  ['r018', 'Brick Parapet Corner Pier & Lamp', 'standard', [1.2, 1.2, 2.0], [2200, 16000],
    'Aged red brick corner pier with stepped limestone coping cap and wrought-iron carriage lantern.'],
  ['r019', 'Galvanized Spiral Ductwork Run', 'standard', [3.2, 1.0, 1.2], [2200, 16000],
    'Elevated round spiral-seam galvanized HVAC duct segment on steel trapeze sleepers with flanged elbow.'],
  ['r020', 'Cast-Iron Rooftop Bollard Lantern', 'starter', [0.5, 0.5, 1.1], [1600, 12000],
    'Louvered cast-iron pathway bollard with frosted glass diffuser and warm tungsten core glow.'],
  ['r021', 'Ballasted Dual-Panel Solar Rack', 'standard', [2.4, 1.8, 1.4], [2500, 18000],
    'Tilted brushed-aluminum photovoltaic rack weighed down by honed limestone ballast blocks and junction conduit.'],
  ['r022', 'Brick & Louver Elevator Machine Vent', 'standard', [1.8, 1.4, 1.8], [2400, 18000],
    'Compact brick mechanical shaft housing with heavy galvanized intake louvers and copper cap flashing.'],
  ['r023', 'Slatted Cedar Windbreak Screen', 'starter', [2.4, 0.6, 2.0], [1800, 14000],
    'Freestanding weathered cedar louver privacy screen framed in dark cast iron with weighted limestone feet.'],
  ['r024', 'Caged Steel Parapet Access Ladder', 'standard', [1.1, 1.1, 3.2], [2200, 16000],
    'Vertical cast-iron access ladder with safety hoop cage and roof parapet gooseneck grab rails.'],
  ['r025', 'Copper Roof Scupper & Collector Head', 'starter', [0.9, 0.8, 1.1], [1800, 12000],
    'Aged verdigris copper architectural rainwater leader head with decorative straps and overflow spout.'],
  ['r026', 'Rooftop Architectural Flagpole Base', 'starter', [1.0, 1.0, 3.8], [1800, 14000],
    'Tapered brushed-aluminum rooftop mast with cast-iron tilting shoe base, cleat, and finial ball.'],
  ['r027', 'Insulated Steam Pipe Expansion Loop', 'standard', [2.8, 1.2, 1.6], [2400, 18000],
    'Aluminum-jacketed horizontal steam riser expansion loop supported on cast-iron roller stanchions.'],
  ['r028', 'Galvanized Rooftop Maintenance Locker', 'starter', [1.5, 0.9, 1.7], [2000, 15000],
    'Sloped-top weathered galvanized steel tool cabinet with twin louvered doors, hasp latch, and skid feet.'],
  ['r029', 'Anemometer & Weather Station Mast', 'standard', [1.0, 1.0, 2.8], [2200, 16000],
    'Rooftop tripod weather mast with rotating cup anemometer, wind vane, radiation shield, and solar trickle cell.'],
  ['r030', 'Cedar & Limestone Terrace Bar Counter', 'standard', [2.6, 1.0, 1.2], [2500, 18000],
    'Slatted cedar outdoor counter topped with honed limestone slab, cast-iron footrail, and copper under-bar trim.'],
  ['r031', 'Galvanized Grease Duct Upblast Stack', 'standard', [1.4, 1.4, 2.6], [2400, 18000],
    'Heavy welded galvanized restaurant exhaust riser with bolted cleanout hatch, guy wires, and grease trough.'],
  ['r032', 'Frameless Glass Rooftop Windscreen', 'starter', [2.4, 0.5, 1.6], [1800, 12000],
    'Honed limestone curb base supporting cast-iron spigots and frosted-edge architectural laminated glass panels.'],
  ['r033', 'Stepped Limestone Parapet Coping Segment', 'starter', [2.4, 0.7, 1.2], [1600, 12000],
    'Modular aged red brick parapet wall section capped with weathered beveled limestone coping and copper drip.'],
  ['r034', 'Trellis Cedar Planter with Climbing Ivy', 'standard', [1.8, 0.8, 2.2], [2600, 20000],
    'Weathered cedar trough planter integrated with a steel-and-cedar lattice trellis draped in dark evergreen vines.'],
  ['r035', 'Aviation Obstruction Beacon Mast', 'starter', [0.8, 0.8, 2.6], [1800, 14000],
    'Guyed galvanized conduit mast with twin caged warm-amber aviation obstruction lanterns and junction base.'],
  ['r036', 'Louvered Rooftop Transformer Cabinet', 'standard', [1.8, 1.4, 1.7], [2500, 18000],
    'Heavy ribbed cast-iron and galvanized step-down electrical enclosure on limestone pad with cooling fins.'],
  ['r037', 'Staved Rainwater Cistern Barrel', 'starter', [1.2, 1.2, 1.5], [2200, 15000],
    'Compact cedar stave catchment barrel with iron hoops, copper downspout diverter, and brass spigot.'],
  ['r038', 'Hip-Roof Pyramid Architectural Skylight', 'standard', [2.2, 2.2, 1.4], [2400, 18000],
    'Cast-iron mullioned four-sided pyramid skylight glazed with frosted architectural glass on a limestone curb.'],
  ['r039', 'Skyline-Golf Tee Marker & Score Podium', 'standard', [1.2, 0.9, 1.3], [2200, 16000],
    'Architectural cedar and cast-iron rooftop mini-golf tee podium with illuminated warm score tray and copper plaque.'],
  ['r040', 'Modular Cedar & Slate Duckboard Deck Tile', 'starter', [2.0, 2.0, 0.25], [1600, 12000],
    'Interlocking weathered cedar walkway boardwalk panel over dark slate membrane sleeper pedestals.'],
];

for (const row of SLOTS) {
  const [item_id, title, tier, [bx, by, bz], [minTris, maxTris], summary, anchor] = row;
  const points = tier === 'starter' ? 3 : tier === 'standard' ? 6 : 12;
  const effort = tier === 'starter' ? 'light' : tier === 'standard' ? 'standard' : 'heavy';

  const doc = {
    item_id,
    title,
    points,
    slot_path: `parts/${item_id}`,
    detail: {
      summary,
      effort,
      tier,
      measures: [
        `${minTris.toLocaleString()} to ${maxTris.toLocaleString()} tris`,
        `footprint <= ${bx}m x ${by}m, height <= ${bz}m`,
        'shared kit/materials PBR textures only',
        '3-file bundle: build.py + part.gltf + part.json',
      ],
    },
    spec: {
      tier,
      coordinate_system: 'glTF +Y up (Blender +Z up), origin at base center (0,0,0), real-world meters',
      bounds_m: {
        max_width_x: bx,
        max_depth_z: by,
        max_height_y: bz,
        ground_tolerance_m: 0.025,
        center_tolerance_m: 0.25,
      },
      ...(anchor ? { scene_anchor: anchor } : {}),
      allowed_materials: ALL_MATERIALS,
      limits: {
        min_triangles: minTris,
        max_triangles: maxTris,
        max_textures: 24,
        max_texture_dim: 1024,
        max_bytes: 2097152,
        max_build_py_bytes: 65536,
        max_files: 3,
      },
      lookdev_preset: 'golden_hour',
    },
  };

  writeFileSync(join(ITEMS_DIR, `${item_id}.json`), JSON.stringify(doc, null, 2) + '\n');
}

console.log(`Generated ${SLOTS.length} rooftop slot specs in desk/items/`);
