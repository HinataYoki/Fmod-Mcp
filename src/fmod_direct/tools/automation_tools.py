# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
import math

from fmod_direct.constants import MAX_AUTOMATION_POINTS
from fmod_direct.error_codes import ErrorCode, FmodMCPError

# Only automate these numeric Studio properties, when the target exposes them.
ALLOWED_AUTOMATOR_PROPERTIES = ("volume", "pitch", "gain")

# curve.addAutomationPoint(position, value): `position` must fall within the
# driving parameter's range (parameter-driven) or the event timeline's range
# (timeline-driven); `value` must be in the automated property's range.
ALLOWED_DRIVER_TYPES = ("parameter", "timeline")

# Guard rails for a single curve; parameter-driven volumes are typically a
# handful of points (map position -> db), so this keeps a batch call small
# and a runaway model from pinning Studio's main thread.
MAX_POINTS = MAX_AUTOMATION_POINTS

# Studio creates another curve every time addAutomationCurve is called. Resolve
# and validate the driver and existing positions before touching the mixer.
_ADD_POINTS = """
var t=L(p.target), timeline=p.driver_type==="timeline";
var driver=timeline?L(p.driver,"Event"):L(p.driver,["ParameterPreset","GameParameter","ParameterProxy"]);
var drv=timeline?driver.timeline:(driver.parameter||driver.preset||driver);
if(!drv || !G(drv))throw Error("Invalid automation driver");
if(!t.addAutomator||typeof t[p.property]!=="number")throw Error("Expected an automatable numeric property");
if(timeline){
  var strip=t.owner&&t.owner.bus?t.owner.bus:t;
  var track=strip.groupTrack||strip.returnTrack;
  var event=track?track.event:strip.event;
  if(G(event)!==G(driver))throw Error("Timeline must belong to the target event");
}
var automator=(t.automators||[]).filter(function(a){return a.nameOfPropertyBeingAutomated===p.property;})[0];
var matches=(automator?automator.automationCurves:[]).filter(function(c){return G(c.parameter)===G(drv);});
if(matches.length>1)throw Error("Multiple automation curves for this driver; inspect first");
var curve=matches[0],existing=curve?curve.automationPoints:[],todo=[];
p.points.forEach(function(pair){
  if(timeline?pair[0]<0:(pair[0]<drv.minimum||pair[0]>drv.maximum))throw Error("Point outside driver range");
  var same=existing.filter(function(pt){return pt.position===pair[0];});
  if(same.length>1 || (same.length && Math.abs(same[0].value-pair[1])>0.00001))
    throw Error("Point already exists at "+pair[0]+"; inspect the curve");
  if(!same.length)todo.push(pair);
});
var added=[],newAutomator=!automator,newCurve=!curve;
try{
  if(!automator)automator=t.addAutomator(p.property);
  if(!automator)throw Error("Property cannot be automated: "+p.property);
  if(!curve)curve=automator.addAutomationCurve(drv);
  if(!curve||G(curve.parameter)!==G(drv))throw Error("Automation curve driver mismatch");
  todo.forEach(function(pair){
    var pt=curve.addAutomationPoint(pair[0],pair[1]);
    if(pt)added.push(pt);
    if(!pt||Math.abs(pt.position-pair[0])>0.0000001||Math.abs(pt.value-pair[1])>0.00001)
      throw Error("Automation point read-back failed");
  });
  return {guid:G(curve),target:p.target,property:p.property,driver_type:p.driver_type,
          driver:p.driver,points:p.points.length,added:added.length};
}catch(err){
  if(newAutomator&&automator)project.deleteObject(automator);
  else if(newCurve&&curve)project.deleteObject(curve);
  else added.reverse().forEach(function(pt){project.deleteObject(pt);});
  throw err;
}
"""


def _check_property(prop: str) -> None:
    if prop not in ALLOWED_AUTOMATOR_PROPERTIES:
        raise FmodMCPError(
            ErrorCode.INVALID_TYPE,
            f"invalid automatable property {prop!r}; use one of "
            f"{', '.join(ALLOWED_AUTOMATOR_PROPERTIES)}",
        )


def _check_points(points) -> list[list[float]]:
    if not isinstance(points, list) or not points:
        raise FmodMCPError(ErrorCode.INVALID_PARAMETER, "points must be a non-empty list")
    if len(points) > MAX_POINTS:
        raise FmodMCPError(ErrorCode.VALUE_OUT_OF_RANGE, f"too many points (max {MAX_POINTS})")
    clean = []
    for pt in points:
        if not (isinstance(pt, (list, tuple)) and len(pt) == 2):
            raise FmodMCPError(
                ErrorCode.INVALID_PARAMETER,
                "each point must be [position, value]",
            )
        try:
            pair = [float(pt[0]), float(pt[1])]
            if not all(math.isfinite(value) for value in pair):
                raise ValueError("Non-finite point")
            clean.append(pair)
        except (TypeError, ValueError) as e:
            raise FmodMCPError(ErrorCode.INVALID_PARAMETER, f"point values must be numbers: {e}")
    return clean


def register(mcp, client):

    @mcp.tool()
    async def automation_add_curve(
        target: str,
        property: str,
        driver: str,
        points: list[list[float]],
        driver_type: str = "parameter",
    ) -> dict[str, object]:
        """Bind a property to a curve so it changes as the driver changes —
        e.g. crossfade music layers by automating each layer's `volume`
        against an "Intensity" parameter. Reuses an existing curve for the
        same target/property/driver if one exists (adding these points to
        it). Repeating an identical point is a no-op. A different value at an occupied position is rejected.

        Args:
            target: Mixer group/bus/VCA/event mixer group or effect GUID.
                    For a track use its mixerGroupGuid.
            property: 'volume' | 'pitch' | 'gain'.
            driver: 'parameter:/Name' (parameter-driven) or 'event:/...'
                    (timeline-driven).
            driver_type: 'parameter' | 'timeline'.
            points: [[position, value], ...]. Parameter-driven: position is
                    a parameter value. Timeline-driven: position is seconds.
        """
        _check_property(property)
        if driver_type not in ALLOWED_DRIVER_TYPES:
            raise FmodMCPError(
                ErrorCode.INVALID_TYPE,
                f"invalid driver_type {driver_type!r}; use parameter | timeline",
            )
        pts = _check_points(points)

        if len({pt[0] for pt in pts}) != len(pts):
            raise ValueError("Provide one automation point per position")
        if driver_type == "timeline" and any(pt[0] < 0 for pt in pts):
            raise ValueError("Timeline positions must be non-negative")
        return await client.execute(
            _ADD_POINTS,
            target=target,
            property=property,
            driver=driver,
            driver_type=driver_type,
            points=pts,
        )

    @mcp.tool()
    async def automation_add(
        target: str,
        property: str,
        driver: str,
        driver_type: str = "parameter",
        position: float = 0.0,
        value: float = 0.0,
    ) -> dict[str, object]:
        """Add one point to an existing curve (or start a new one). Same
        target/driver/property reuses the matching curve.

        Args:
            target: Mixer group/bus/VCA/event mixer group {guid}.
            property: 'volume' | 'pitch' | 'gain'.
            driver: 'parameter:/Name' or 'event:/...'.
            driver_type: 'parameter' | 'timeline'.
            position: Parameter value or timeline seconds.
            value: Mapped property value.
        """
        response = await automation_add_curve(
            target, property, driver, [[position, value]], driver_type
        )
        result = response["result"]
        result["curveGuid"] = result["guid"]
        result.update(position=position, value=value)
        return response

    @mcp.tool()
    async def automation_list(target: str, property: str = "volume") -> dict[str, object]:
        """List the real automation curves + points on a target's automator
        for a given property — every curve's guid, the driver parameter it's
        bound to, and its actual [position, value] points.

        Args:
            target: The automated object (mixer group, bus, VCA, event).
            property: 'volume' | 'pitch' | 'gain' (default 'volume').
        """
        _check_property(property)
        return await client.execute(
            """
            var t=L(p.target);
            var automator=(t.automators||[]).filter(function(a){
              return a.nameOfPropertyBeingAutomated===p.property;
            })[0];
            var curves=(automator?automator.automationCurves:[]).map(function(c){
              var pts=c.automationPoints.map(function(pt){return [pt.position,pt.value];});
              pts.sort(function(a,b){return a[0]-b[0];});
              return {guid:G(c),driverGuid:G(c.parameter),points:pts};
            });
            return {target:p.target,property:p.property,available:!!t.automators,curves:curves};
            """,
            target=target,
            property=property,
        )
