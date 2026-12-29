/* Project native Studio objects onto plain values. */
function reference(item) {
  return {guid: G(item), path: P(item), name: N(item)};
}
function instances(model) {
  return project.model[model].findInstances();
}
function bankPaths(event) {
  return event.banks.map(P).sort();
}
function parameterData(parameter) {
  var owner = parameter.presetOwner;
  return {guid: G(parameter), name: N(owner), type: parameter.parameterType,
          minimum: parameter.minimum, maximum: parameter.maximum, initial: parameter.initialValue,
          global: !!parameter.isGlobal, labels: parameter.enumerationLabels || []};
}
function eventParameter(event, name) {
  var found=event.getParameterPresets().filter(function(k){return N(k.presetOwner)===name;});
  if(found.length!==1)throw Error("Parameter missing or ambiguous: "+name);
  return found[0];
}
function checkParameterValue(param, value) {
  var kind=param.parameterType, types=project.parameterType;
  var discrete=kind===types.UserDiscrete||kind===types.UserEnumeration;
  if(value<param.minimum || value>param.maximum ||
     (discrete && (Math.floor(value)!==value || value===param.maximum)) ||
     (kind===types.UserEnumeration && value>=param.enumerationLabels.length))
    throw Error("Value outside parameter range or not an integer for a discrete parameter");
}
function summary(event) {
  return {guid: G(event), path: P(event), name: N(event),
          banks: bankPaths(event), bus: P(event.mixerInput && event.mixerInput.output),
          spatial: event.is3D(), volume_db: event.mixer.masterBus.volume,
          max_voices: event.automatableProperties.maxVoices};
}
function effectInfo(strip) {
  var chain = strip && strip.effectChain;
  return (chain && chain.effects || []).map(function(f){return {guid:G(f), type:f.entity};});
}
function detail(event) {
  var row = summary(event);
  row.parameters = event.getParameterPresets().map(parameterData);
  row.effects = effectInfo(event.mixer.masterBus);
  row.marker_tracks = (event.markerTracks||[]).map(G);
  row.spatial_settings = {minimum:event.automatableProperties.minimumDistance,
      maximum:event.automatableProperties.maximumDistance, audition:event.get3DAttributes()};
  row.tracks = event.groupTracks.map(function(t) {
    var strip = t.mixerGroup;
    return {guid:G(t), strip:G(strip), name:N(strip), volume_db:strip.volume,
            effects:effectInfo(strip), instruments:t.modules.map(function(m) {
      var sounds = m.sounds || [];
      return {guid:G(m), type:m.entity, start:m.start, length:m.length, volume_db:m.volume,
              asset:m.audioFile && m.audioFile.assetPath, variants:sounds.map(function(s){
                return {guid:G(s), type:s.entity, asset:s.audioFile && s.audioFile.assetPath};
              })};
    })};
  });
  return row;
}
function page(items) {
  items.sort(function(a,b){
    var left = String(a.path || a.name || a.guid), right = String(b.path || b.name || b.guid);
    return left < right ? -1 : (left > right ? 1 : 0);
  });
  var end = p.offset + p.limit;
  return {total: items.length, offset: p.offset, next_offset: end < items.length ? end : null,
          items: items.slice(p.offset, end)};
}
function contains(value, query) {
  return !query || String(value || "").toLowerCase().indexOf(query.toLowerCase()) >= 0;
}
