/* Typed operations shared by a preview and its guarded apply. */
function bus(target) {
  var item=L(target);
  if (item.entity!=="MixerGroup" && item.entity!=="MixerMaster")
    throw Error("Expected a project bus, not an event track: "+target);
  return item;
}
function checkedName(value) {
  if(value==="." || value===".." || !value.trim() || value!==value.trim() || /[\\/\x00-\x1f]/.test(value))
    throw Error("Expected one non-empty name, without slashes or surrounding whitespace");
  return value;
}
function sameVolume(a,b){return Math.abs(a-b)<0.0001;}
function setBanks(row,banks) {
  var refs=banks.map(function(b){return {path:P(b),guid:G(b)};});
  refs.sort(function(a,b){return a.path<b.path?-1:a.path>b.path?1:0;});
  row.banks=refs.map(function(b){return b.path;});
  row.bank_guids=refs.map(function(b){return b.guid;});
}
function snapshotEvent(e) {
  var row=summary(e);
  row.bus_guid=G(e.mixerInput&&e.mixerInput.output);
  setBanks(row,e.banks);
  return row;
}
function validateResult(e,after) {
  var got=snapshotEvent(e);
  if(!sameVolume(got.volume_db,after.volume_db) || got.max_voices!==after.max_voices ||
     got.path!==after.path || got.name!==after.name || got.bus!==after.bus || got.bus_guid!==after.bus_guid ||
     JSON.stringify(got.bank_guids)!==JSON.stringify(after.bank_guids) ||
     JSON.stringify(got.banks)!==JSON.stringify(after.banks))
    throw Error("Studio read-back mismatch "+got.path+"; inspect the event");
  return got;
}
function change(e,from,to) {
  if (from.name!==to.name) e.name=to.name;
  if (!sameVolume(from.volume_db,to.volume_db)) e.mixer.masterBus.volume=to.volume_db;
  if (from.max_voices!==to.max_voices) e.automatableProperties.maxVoices=to.max_voices;
  if (from.bus_guid!==to.bus_guid) e.mixerInput.output=to.bus_guid ? bus(to.bus_guid) : null;
  var rel=e.relationships.banks;
  to.bank_guids.forEach(function(k){if(from.bank_guids.indexOf(k)<0)rel.add(L(k,"Bank"));});
  from.bank_guids.forEach(function(k){if(to.bank_guids.indexOf(k)<0)rel.remove(L(k,"Bank"));});
  return validateResult(e,to);
}
function prepare(changes) {
  var seen={},names={};
  return changes.map(function(c) {
    var e=L(c.target,"Event"),old=snapshotEvent(e);
    if(seen[old.guid])throw Error("Duplicate target: "+old.path);
    seen[old.guid]=true;
    var after=snapshotEvent(e);
    if(c.name!==undefined && c.name!==e.name){
      after.name=checkedName(c.name);
      after.path=old.path.slice(0,old.path.lastIndexOf("/")+1)+after.name;
      uniqueName(e.folder.items,after.name,e);
    }
    var key=after.path.toLowerCase();
    if(names[key])throw Error("Duplicate destination: "+after.path);
    names[key]=true;
    if(c.volume_db!==undefined)after.volume_db=c.volume_db;
    if(c.max_voices!==undefined)after.max_voices=c.max_voices;
    if(c.bus!==undefined){
      var output=bus(c.bus);
      after.bus=P(output);
      after.bus_guid=G(output);
    }
    if(c.banks!==undefined)setBanks(after,c.banks.map(function(k){return L(k,"Bank");}));
    if(after.banks.some(function(k,i,a){return i>0 && a[i-1]===k;}))
      throw Error("Duplicate bank assignment");
    return {before:old,after:after};
  });
}
function applyChanges(changes,expected) {
  var planned=prepare(changes);
  if(JSON.stringify(planned)!==JSON.stringify(expected))
    throw Error("Stale preview: event, bank or routing changed. Request a new preview.");
  var touched=[],result=[];
  try {
    planned.forEach(function(row) {
      var e=L(row.before.guid,"Event");
      touched.push(row);
      result.push(change(e,row.before,row.after));
    });
    return {applied:result.length,events:result};
  }catch(err){
    var failures=[];
    touched.reverse().forEach(function(row) {
      try {var e=L(row.before.guid,"Event");change(e,snapshotEvent(e),row.before);}
      catch(restore){failures.push(row.before.path+" "+String(restore));}
    });
    throw Error(String(err)+(failures.length?"; rollback failed: "+failures.join(", "):"; previous values restored"));
  }
}
