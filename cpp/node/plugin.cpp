// cityLayout.mll: the cityLayout node in C++. Its inputs are exactly the Python node's
// (src/citymaya/node.py); its outputs are the layout generate() gives for them, computed by the
// C++ core whenever an output is read after an input changed. The outputs are never saved.

#include <maya/MArrayDataHandle.h>
#include <maya/MDataBlock.h>
#include <maya/MDataHandle.h>
#include <maya/MDistance.h>
#include <maya/MDoubleArray.h>
#include <maya/MFnCompoundAttribute.h>
#include <maya/MFnDoubleArrayData.h>
#include <maya/MFnGeometryData.h>
#include <maya/MFnMatrixAttribute.h>
#include <maya/MFnMessageAttribute.h>
#include <maya/MFnNumericAttribute.h>
#include <maya/MFnNurbsCurve.h>
#include <maya/MFnPlugin.h>
#include <maya/MFnStringArrayData.h>
#include <maya/MFnTypedAttribute.h>
#include <maya/MFnUnitAttribute.h>
#include <maya/MGlobal.h>
#include <maya/MMatrix.h>
#include <maya/MNodeClass.h>
#include <maya/MPlug.h>
#include <maya/MPoint.h>
#include <maya/MPxNode.h>
#include <maya/MStringArray.h>
#include <maya/MTypeId.h>

#include <algorithm>
#include <optional>
#include <string>
#include <vector>

#include "citylayout.hpp"

namespace {

using citylayout::LayoutError;
using citylayout::Point;

struct Setting {
    const char* name;
    double value;
    bool integer;
};

// node.settings(), in its order: the Params fields, the tool's own, then the road settings. Those
// change no lot or box, so Python reads them and this node only holds them.
const Setting SETTINGS[] = {
    {"block_size", 20.0, false},   {"street_width", 6.0, false},   {"lots_per_side", 2, true},
    {"gap", 1.0, false},           {"min_height", 3.0, false},     {"max_height", 60.0, false},
    {"falloff_radius", 80.0, false}, {"min_density", 0.35, false}, {"height_jitter", 0.2, false},
    {"seed", 0, true},             {"fit_tolerance", 0.25, false}, {"grid_angle", 0.0, false},
    {"sidewalk_width", 1.0, false}, {"curb_height", 0.15, false},  {"corner_radius", 1.5, false},
    {"gutter_width", 0.3, false},  {"crown_height", 0.1, false},
};
constexpr int SETTING_COUNT = sizeof(SETTINGS) / sizeof(SETTINGS[0]);
constexpr int FIT_TOLERANCE = 10, GRID_ANGLE = 11;  // indexes into SETTINGS
constexpr int SAMPLES = 200;  // rules.sample_params

class CityLayoutNode : public MPxNode {
public:
    static const MTypeId id;
    static void* creator() { return new CityLayoutNode; }
    static MStatus initialize();
    MStatus compute(const MPlug& plug, MDataBlock& data) override;

private:
    static MObject settings[SETTING_COUNT];
    static MObject outline, centers, center[3], map_origin_x, map_origin_z, map_cell, map_columns,
        map_values;
    static MObject ok, message, angle, fit_angle, lot_ids, lot_corners, lot_influence,
        box_lot_ids, box_centers, box_widths, box_depths, box_heights, blocks;
    static std::vector<MObject> outputs;
};

const MTypeId CityLayoutNode::id(0x0007F001);  // node.TYPE_ID: the two nodes are one type
MObject CityLayoutNode::settings[SETTING_COUNT];
MObject CityLayoutNode::outline, CityLayoutNode::centers, CityLayoutNode::center[3],
    CityLayoutNode::map_origin_x, CityLayoutNode::map_origin_z, CityLayoutNode::map_cell,
    CityLayoutNode::map_columns, CityLayoutNode::map_values;
MObject CityLayoutNode::ok, CityLayoutNode::message, CityLayoutNode::angle,
    CityLayoutNode::fit_angle, CityLayoutNode::lot_ids, CityLayoutNode::lot_corners,
    CityLayoutNode::lot_influence, CityLayoutNode::box_lot_ids, CityLayoutNode::box_centers,
    CityLayoutNode::box_widths, CityLayoutNode::box_depths, CityLayoutNode::box_heights,
    CityLayoutNode::blocks;
std::vector<MObject> CityLayoutNode::outputs;

MStatus CityLayoutNode::initialize() {
    outputs.clear();  // a reloaded plug-in registers new attributes
    MFnNumericAttribute numeric;
    for (int i = 0; i < SETTING_COUNT; ++i) {
        const Setting& s = SETTINGS[i];
        settings[i] = numeric.create(s.name, s.name,
                                     s.integer ? MFnNumericData::kInt : MFnNumericData::kDouble,
                                     s.value);
        numeric.setStorable(true);
        numeric.setKeyable(true);
        addAttribute(settings[i]);
    }
    MFnTypedAttribute typed;
    outline = typed.create("outline", "outline", MFnData::kNurbsCurve);
    addAttribute(outline);
    addAttribute(typed.create("ground", "ground", MFnData::kMesh));
    map_values = typed.create("map_values", "map_values", MFnData::kDoubleArray);
    addAttribute(map_values);
    addAttribute(typed.create("map_image_values", "map_image_values", MFnData::kDoubleArray));
    // The files the artist swapped road shapes for: one per citylayout.roads.KIT_SHAPES.
    for (const char* name : {"map_image", "road_block", "road_street", "road_corner", "road_tee",
                             "road_diagonal", "road_inner_corner", "road_cross"}) {
        addAttribute(typed.create(name, name, MFnData::kString));
    }
    map_origin_x = numeric.create("map_origin_x", "map_origin_x", MFnNumericData::kDouble, 0.0);
    addAttribute(map_origin_x);
    map_origin_z = numeric.create("map_origin_z", "map_origin_z", MFnNumericData::kDouble, 0.0);
    addAttribute(map_origin_z);
    map_cell = numeric.create("map_cell", "map_cell", MFnNumericData::kDouble, 0.0);
    addAttribute(map_cell);
    map_columns = numeric.create("map_columns", "map_columns", MFnNumericData::kInt, 0);
    addAttribute(map_columns);
    addAttribute(numeric.create("map_rows", "map_rows", MFnNumericData::kInt, 0));
    MFnUnitAttribute unit;
    MFnCompoundAttribute compound;
    const char* axes[] = {"centerX", "centerY", "centerZ"};
    for (int i = 0; i < 3; ++i) {
        center[i] = unit.create(axes[i], axes[i], MFnUnitAttribute::kDistance, 0.0);
    }
    centers = compound.create("centers", "centers");
    for (const MObject& axis : center) {
        compound.addChild(axis);
    }
    compound.setArray(true);
    addAttribute(centers);
    MFnMessageAttribute link;
    for (const char* name : {"boxes", "streets", "cube", "placement_group"}) {
        addAttribute(link.create(name, name));
    }
    MObject placements = numeric.create("placements", "placements", MFnNumericData::kBoolean, 0);
    numeric.setArray(true);
    addAttribute(placements);
    MFnMatrixAttribute matrix;
    MObject matrices = matrix.create("placement_matrices", "placement_matrices");
    matrix.setArray(true);
    addAttribute(matrices);

    auto output = [](MObject attribute, MFnAttribute&& fn) {
        fn.setStorable(false);
        fn.setWritable(false);
        addAttribute(attribute);
        outputs.push_back(attribute);
        return attribute;
    };
    auto boolean = [&](const char* name) {
        MObject a = numeric.create(name, name, MFnNumericData::kBoolean, 1);
        return output(a, MFnNumericAttribute(a));
    };
    auto number = [&](const char* name) {
        MObject a = numeric.create(name, name, MFnNumericData::kDouble, 0.0);
        return output(a, MFnNumericAttribute(a));
    };
    auto data = [&](const char* name, MFnData::Type type) {
        MObject a = typed.create(name, name, type);
        return output(a, MFnTypedAttribute(a));
    };
    ok = boolean("ok");
    message = data("error_message", MFnData::kString);
    angle = number("angle");
    fit_angle = number("fit_angle");
    lot_ids = data("lot_ids", MFnData::kStringArray);
    lot_corners = data("lot_corners", MFnData::kDoubleArray);
    lot_influence = data("lot_influence", MFnData::kDoubleArray);
    box_lot_ids = data("box_lot_ids", MFnData::kStringArray);
    box_centers = data("box_centers", MFnData::kDoubleArray);
    box_widths = data("box_widths", MFnData::kDoubleArray);
    box_depths = data("box_depths", MFnData::kDoubleArray);
    box_heights = data("box_heights", MFnData::kDoubleArray);
    blocks = data("blocks", MFnData::kDoubleArray);

    std::vector<MObject> inputs = {outline, centers, center[0], center[1], center[2],
                                   map_origin_x, map_origin_z, map_cell, map_columns, map_values};
    for (int i = 0; i <= GRID_ANGLE; ++i) {
        if (i != FIT_TOLERANCE) {  // used by the tool, not generate(), like all past GRID_ANGLE
            inputs.push_back(settings[i]);
        }
    }
    for (const MObject& in : inputs) {
        for (const MObject& out : outputs) {
            attributeAffects(in, out);
        }
    }
    return MS::kSuccess;
}

// scene._sample: 200 points (x, z) along the closed curve, world space, in scene units.
std::vector<Point> sample(MDataHandle handle) {
    MObject data = handle.asNurbsCurve();
    if (data.isNull()) {
        throw LayoutError("connect a closed NURBS curve to the city's outline");
    }
    MFnNurbsCurve curve(data);
    if (curve.form() == MFnNurbsCurve::kOpen) {
        throw LayoutError("the curve must be closed (Curves > Open/Close)");
    }
    MMatrix world;
    MFnGeometryData(data).getMatrix(world);
    double start = 0.0, end = 0.0;
    curve.getKnotDomain(start, end);
    std::vector<Point> points;
    for (int k = 0; k < SAMPLES; ++k) {
        MPoint p;
        curve.getPointAtParam(start + (end - start) * k / SAMPLES, p, MSpace::kObject);
        p *= world;
        points.push_back({MDistance::internalToUI(p.x), MDistance::internalToUI(p.z)});
    }
    return points;
}

std::vector<double> doubles(MDataHandle handle) {
    MObject data = handle.data();
    if (data.isNull()) {
        return {};
    }
    MDoubleArray values = MFnDoubleArrayData(data).array();
    std::vector<double> out(values.length());
    for (unsigned i = 0; i < values.length(); ++i) {
        out[i] = values[i];
    }
    return out;
}

void set_doubles(MDataBlock& block, const MObject& attribute, const std::vector<double>& values) {
    MDoubleArray array(values.data(), static_cast<unsigned>(values.size()));
    block.outputValue(attribute).setMObject(MFnDoubleArrayData().create(array));
}

void set_strings(MDataBlock& block, const MObject& attribute, const MStringArray& values) {
    block.outputValue(attribute).setMObject(MFnStringArrayData().create(values));
}

MStatus CityLayoutNode::compute(const MPlug& plug, MDataBlock& block) {
    bool asked = false;
    for (const MObject& out : outputs) {
        asked = asked || plug == out;
    }
    if (!asked) {
        return MS::kUnknownParameter;
    }
    try {
        // A deleted curve or center leaves its last value here, so connections are what count.
        // Python reads the curve before generate() checks anything: its refusal comes first.
        if (!MPlug(thisMObject(), outline).isDestination()) {
            throw LayoutError("the city's curve was deleted: undo the delete");
        }
        std::vector<Point> points = sample(block.inputValue(outline));
        std::vector<Point> spots;
        MPlug linked(thisMObject(), centers);
        MArrayDataHandle elements = block.inputArrayValue(centers);
        for (unsigned i = 0; i < elements.elementCount(); ++i) {
            elements.jumpToArrayElement(i);
            if (!linked.elementByLogicalIndex(elements.elementIndex()).isDestination()) {
                continue;
            }
            MDataHandle element = elements.inputValue();
            spots.push_back({MDistance::internalToUI(element.child(center[0]).asDouble()),
                             MDistance::internalToUI(element.child(center[2]).asDouble())});
        }
        auto setting = [&](int i) { return block.inputValue(settings[i]); };
        citylayout::Params params;
        params.block_size = setting(0).asDouble();
        params.street_width = setting(1).asDouble();
        params.lots_per_side = setting(2).asInt();
        params.gap = setting(3).asDouble();
        params.min_height = setting(4).asDouble();
        params.max_height = setting(5).asDouble();
        params.falloff_radius = setting(6).asDouble();
        params.min_density = setting(7).asDouble();
        params.height_jitter = setting(8).asDouble();
        params.seed = setting(9).asInt();
        double turn = setting(GRID_ANGLE).asDouble();

        std::optional<citylayout::PaintedMap> painted;  // scene.painted_map
        std::vector<double> values = doubles(block.inputValue(map_values));
        if (!values.empty()) {
            int columns = block.inputValue(map_columns).asInt();
            if (columns < 1) {
                throw LayoutError("map_columns must be at least 1, got " +
                                  std::to_string(columns));
            }
            citylayout::PaintedMap map{{block.inputValue(map_origin_x).asDouble(),
                                        block.inputValue(map_origin_z).asDouble()},
                                       block.inputValue(map_cell).asDouble(),
                                       {}};
            for (size_t i = 0; i < values.size(); i += columns) {
                size_t last = std::min(values.size(), i + columns);
                map.values.emplace_back(values.begin() + i, values.begin() + last);
            }
            painted = map;
        }

        citylayout::Layout layout = citylayout::generate(points, spots, params, painted, turn);
        double fit = citylayout::grid_angle(citylayout::parse_outline(points));

        MStringArray ids, box_ids;
        std::vector<double> corners, influence, middles, widths, depths, heights, quads;
        for (const citylayout::Lot& lot : layout.lots) {
            ids.append(lot.id.c_str());
            for (const Point& c : lot.corners) {
                corners.insert(corners.end(), {c.x, c.z});
            }
            influence.push_back(lot.influence);
        }
        for (const citylayout::Box& box : layout.boxes) {
            box_ids.append(box.lot_id.c_str());
            middles.insert(middles.end(), {box.center.x, box.center.z});
            widths.push_back(box.width);
            depths.push_back(box.depth);
            heights.push_back(box.height);
        }
        for (const citylayout::Quad& quad : layout.blocks) {
            for (const Point& c : quad) {
                quads.insert(quads.end(), {c.x, c.z});
            }
        }
        block.outputValue(angle).setDouble(layout.angle);
        block.outputValue(fit_angle).setDouble(fit);
        set_strings(block, lot_ids, ids);
        set_doubles(block, lot_corners, corners);
        set_doubles(block, lot_influence, influence);
        set_strings(block, box_lot_ids, box_ids);
        set_doubles(block, box_centers, middles);
        set_doubles(block, box_widths, widths);
        set_doubles(block, box_depths, depths);
        set_doubles(block, box_heights, heights);
        set_doubles(block, blocks, quads);
        block.outputValue(ok).setBool(true);
        block.outputValue(message).setString("");
    } catch (const LayoutError& error) {  // the other outputs keep the last good layout
        block.outputValue(ok).setBool(false);
        block.outputValue(message).setString(error.what());
    }
    for (const MObject& out : outputs) {
        block.setClean(out);
    }
    return MS::kSuccess;
}

}  // namespace

PLUGIN_EXPORT MStatus initializePlugin(MObject plugin) {
    // A scene can load this plug-in by name while the Python node has the type. Maya would then
    // keep it loaded with no node, and refuse to unload it, so it refuses to load instead.
    if (MNodeClass(CityLayoutNode::id).typeName().length() > 0) {
        MGlobal::displayWarning("cityLayout.mll: the cityLayout node is already loaded (the Python "
                                "node, from cityLayoutPlugin.py), so the C++ node isn't");
        return MS::kFailure;
    }
    return MFnPlugin(plugin, "city-tool", "0.1", "Any")
        .registerNode("cityLayout", CityLayoutNode::id, CityLayoutNode::creator,
                      CityLayoutNode::initialize);
}

PLUGIN_EXPORT MStatus uninitializePlugin(MObject plugin) {
    return MFnPlugin(plugin).deregisterNode(CityLayoutNode::id);
}
