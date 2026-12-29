# Derived from Daniel Hodgetts' Dans_Fmod_Studio_MCP v0.4.0 (Apache-2.0).
# Modified for FMOD Direct MCP: explicit client injection, local policies and Studio 2.04.
from fmod_direct.error_codes import ErrorCode, FmodMCPError
from fmod_direct.tools._common import check_name
from fmod_direct.tools.queries import LIVE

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


def _check_labels(labels: list[str] | None) -> None:
    if not labels or len(set(labels)) != len(labels):
        raise ValueError("UserEnumeration requires distinct non-empty labels")
    for label in labels:
        check_name(label, path_segment=False)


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
            param_type: User | UserEnumeration | UserDiscrete | Speed | SpeedAbsolute |
                        DistanceNormalized | Distance | Direction | Elevation | EventConeAngle |
                        EventOrientation.
            min: Minimum value (default 0).
            max: Inclusive maximum for UserDiscrete. Studio stores one past the last index.
            labels: Required, ordered nonempty labels for UserEnumeration.
        """
        check_name(name)
        if param_type == "UserEnumeration":
            _check_labels(labels)
            min, max = 0, len(labels)
        elif labels is not None or not min < max:
            raise ValueError("Non-enumerations require min < max and no labels")
        if param_type == "UserDiscrete" and not (min.is_integer() and max.is_integer()):
            raise ValueError("UserDiscrete requires integer bounds")
        if param_type not in ALLOWED_PARAM_TYPES:
            raise FmodMCPError(ErrorCode.INVALID_TYPE, f"invalid param_type {param_type!r}")
        return await client.execute(
            """
            var e=L(p.event_target,"Event"),pt=project.parameterType[p.param_type];
            if(pt===undefined)throw Error("Unknown parameter type: "+p.param_type);
            if(e.getParameterPresets().some(function(k){return N(k.presetOwner)===p.name;}))
              throw Error("Parameter already exists on this event: "+p.name);
            if(project.lookup("parameter:/"+p.name))throw Error("Preset exists; use parameter_link");
            uniqueName(project.workspace.masterParameterPresetFolder.items,p.name);
            var def={name:p.name,type:pt,min:p.min,max:p.max};
            if(p.labels)def.enumerationLabels=p.labels;
            var prm=e.addGameParameter(def),actual=prm.preset||prm;
            if(p.param_type==="User"||p.param_type==="UserDiscrete")
              actual.initialValue=Math.max(p.min,Math.min(p.max,actual.initialValue));
            return {guid:G(actual),proxyGuid:G(prm),name:p.name,type:p.param_type,
                    labels:actual.enumerationLabels||[],minimum:actual.minimum,
                    maximum:actual.maximum,initial:actual.initialValue};
            """,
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
            LIVE + 'return L(p.event_target,"Event").getParameterPresets().map(parameterData);',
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
            LIVE
            + """
            var found=eventParameter(L(p.event_target,"Event"),p.parameter_name);
            checkParameterValue(found,p.value);
            var prior=found.initialValue;
            found.initialValue=p.value;
            if(Math.abs(found.initialValue-p.value)>0.000001*Math.max(1,Math.abs(p.value))){
              found.initialValue=prior;
              throw Error("Unexpected initial value; inspect the parameter");
            }
            return {parameter:p.parameter_name,initialValue:found.initialValue};
            """,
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
        _check_labels(labels)
        return await client.execute(
            LIVE
            + """
            var found=eventParameter(L(p.event_target,"Event"),p.parameter_name);
            if(found.parameterType!==project.parameterType.UserEnumeration)
              throw Error("Expected a labeled parameter");
            if(found.initialValue>=p.labels.length)
              throw Error("Set a valid initial value before removing labels");
            var old=found.enumerationLabels.slice(),max=found.maximum;
            function setLabels(labels,upper){
              if(upper>found.maximum)found.maximum=upper;
              found.enumerationLabels=labels;
              if(upper<found.maximum)found.maximum=upper;
            }
            try{
              setLabels(p.labels,p.labels.length);
              if(found.maximum!==p.labels.length||
                 JSON.stringify(found.enumerationLabels)!==JSON.stringify(p.labels))
                throw Error("Label or range read-back failed");
            }catch(err){
              setLabels(old,max);
              throw err;
            }
            return {parameter:p.parameter_name,labels:found.enumerationLabels,maximum:found.maximum};
            """,
            event_target=event_target,
            parameter_name=parameter_name,
            labels=labels,
        )
