# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
from fmod_direct.constants import MAX_NAME_LENGTH
from fmod_direct.error_codes import ErrorCode, FmodMCPError

# The FMOD scripting API distinguishes game parameters (set by the game at
# runtime) from the automation curves on a timeline. These are the documented
# `studio.project.parameterType` members.
ALLOWED_PARAM_TYPES = {
    "User",
    "UserEnumeration",
    "UserDiscrete",
    "Speed",
    "SpeedAbsolute",
    "DistanceNormalized",
    "Distance",
    "Direction",
    "Elevation",
    "EventConeAngle",
    "EventOrientation",
}


def _check_name(name: str) -> None:
    if not name or not name.strip():
        raise FmodMCPError(ErrorCode.VALUE_OUT_OF_RANGE, "name must not be empty")
    if len(name) > MAX_NAME_LENGTH:
        raise FmodMCPError(ErrorCode.VALUE_OUT_OF_RANGE, f"name too long ({MAX_NAME_LENGTH} max)")


def register(mcp, client):

    @mcp.tool()
    async def parameter_add(
        event_target: str,
        name: str,
        param_type: str = "User",
        min: float = 0.0,
        max: float = 1.0,
        labels: list[str] | None = None,
    ) -> dict[str, object]:
        """Add a game parameter to an event. Errors if a parameter with this
        name already exists on the event, rather than creating a duplicate —
        use parameter_set_initial/parameter_list on the existing one instead.

        The parameter is then settable by the game at runtime, or provides an
        automation line target on the event's timeline.

        Args:
            event_target: event:/ path or {guid}.
            name: Parameter name.
            param_type: User | UserEnumeration | Distance | Direction |
                        Elevation | EventConeAngle | EventOrientation.
            min: Minimum value (default 0).
            max: Maximum value (default 1).
            labels: Required, ordered nonempty labels for UserEnumeration.
        """
        _check_name(name)
        if param_type == "UserEnumeration":
            if not labels or len(set(labels)) != len(labels) or not all(v.strip() for v in labels):
                raise ValueError("UserEnumeration requires distinct non-empty labels")
            min, max = 0, len(labels)
        elif labels is not None or not min < max:
            raise ValueError("Non-enumerations require min < max and no labels")
        if param_type not in ALLOWED_PARAM_TYPES:
            raise FmodMCPError(ErrorCode.INVALID_TYPE, f"invalid param_type {param_type!r}")
        return await client.execute(
            "var e=L(p.event_target);"
            "var existing=(e.getParameterPresets?e.getParameterPresets():[])||[];"
            "function pname(item){var rel=item.relationships&&item.relationships.presetOwner;"
            "var dest=rel?rel.destinations:null;return (dest&&dest[0])?N(dest[0]):null;}"
            "for(var i=0;i<existing.length;i++){"
            "if(pname(existing[i])===p.name){throw new Error("
            "'parameter \\''+p.name+'\\' already exists on this event (guid '+"
            "G(existing[i])+'); use parameter_set_initial to change it or "
            "parameter_list to inspect it instead of creating a duplicate.');}}"
            "var pt=studio.project.parameterType[p.param_type];"
            "if(pt===undefined)throw new Error('Unknown parameter type: '+p.param_type);"
            "if(project.lookup('parameter:/'+p.name))throw Error('Preset exists; use parameter_link');"
            "var def={name:p.name,type:pt,min:p.min,max:p.max};"
            "if(p.labels)def.enumerationLabels=p.labels;"
            "var prm=e.addGameParameter(def);"
            "var actual=prm.preset||prm;"
            "return {guid:G(actual),proxyGuid:G(prm),name:p.name,type:p.param_type,"
            "labels:actual.enumerationLabels||[],minimum:actual.minimum,maximum:actual.maximum};",
            event_target=event_target,
            name=name,
            param_type=param_type,
            min=min,
            max=max,
            labels=labels,
        )

    @mcp.tool()
    async def parameter_list(event_target: str) -> dict[str, object]:
        """List an event's game parameters (name + guid). A parameter's name
        lives behind its presetOwner relationship, not a direct property —
        don't read `.name` on the result of getParameterPresets() directly.

        Args:
            event_target: event:/ path or {guid}.
        """
        return await client.execute(
            "var e=L(p.event_target);"
            "var ps=(e.getParameterPresets?e.getParameterPresets():[])||[];"
            "var out=[];"
            "for(var i=0;i<ps.length;i++){"
            "var rel=ps[i].relationships&&ps[i].relationships.presetOwner;"
            "var dest=rel?rel.destinations:null;"
            "out.push({guid:G(ps[i]),name:(dest&&dest[0])?N(dest[0]):null});}"
            "return out;",
            event_target=event_target,
        )

    @mcp.tool()
    async def parameter_set_initial(
        event_target: str, parameter_name: str, value: float
    ) -> dict[str, object]:
        """Set a shared preset initial value. Inspect parameter_usage before editing.

        Args:
            event_target: event:/ path or {guid}.
            parameter_name: Name of the parameter (from parameter_list).
            value: Initial value.
        """
        return await client.execute(
            "var e=L(p.event_target);"
            "var ps=(e.getParameterPresets?e.getParameterPresets():[])||[];"
            "function pname(item){var rel=item.relationships&&item.relationships.presetOwner;"
            "var dest=rel?rel.destinations:null;return (dest&&dest[0])?N(dest[0]):null;}"
            "var found=null;"
            "for(var i=0;i<ps.length;i++){if(pname(ps[i])===p.parameter_name){found=ps[i];break;}}"
            "if(!found)throw new Error('Parameter not found on event: '+p.parameter_name);"
            "found.initialValue=p.value;"
            "return {parameter:p.parameter_name,initialValue:found.initialValue};",
            event_target=event_target,
            parameter_name=parameter_name,
            value=value,
        )

    @mcp.tool()
    async def parameter_set_labels(
        event_target: str, parameter_name: str, labels: list[str]
    ) -> dict[str, object]:
        """Set ordered labels on a shared preset. Check parameter_usage first.

        Args:
            event_target: event:/ path or {guid}.
            parameter_name: The parameter's name.
            labels: Human-readable labels, in order (e.g. ["Off","Quiet","Loud"]).
        """
        if not labels or len(set(labels)) != len(labels) or not all(x.strip() for x in labels):
            raise FmodMCPError(
                ErrorCode.INVALID_PARAMETER,
                "labels must be a non-empty list of strings",
            )
        return await client.execute(
            "var e=L(p.event_target);"
            "var ps=(e.getParameterPresets?e.getParameterPresets():[])||[];"
            "function pname(item){var rel=item.relationships&&item.relationships.presetOwner;"
            "var dest=rel?rel.destinations:null;return (dest&&dest[0])?N(dest[0]):null;}"
            "var found=null;"
            "for(var i=0;i<ps.length;i++){if(pname(ps[i])===p.parameter_name){found=ps[i];break;}}"
            "if(!found)throw new Error('Parameter not found on event: '+p.parameter_name);"
            "if(found.parameterType!==project.parameterType.UserEnumeration)throw Error('Expected a labeled parameter');"
            "found.enumerationLabels=p.labels;"
            "return {parameter:p.parameter_name,labels:found.enumerationLabels};",
            event_target=event_target,
            parameter_name=parameter_name,
            labels=labels,
        )
