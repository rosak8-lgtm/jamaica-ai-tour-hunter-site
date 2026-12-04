import assert from "node:assert/strict";
import fs from "node:fs";
import "./agency-request.js";
const A=globalThis.JamaicaAgencyRequest;
const row={id:"p_"+"a".repeat(24),origin:"Иркутск",country:"Турция",hotel:"TEST",room:"DBL",depart_date:"2027-01-15",nights:5,price_reference_rub:123000,secret:"private"};
const text=A.describe(row,"2 взрослых");
assert.ok(text.includes("Ночей: 5")&&text.includes("Турция")&&text.includes("2 взрослых"));
assert.ok(!text.includes("123000")&&!text.includes("private"));
assert.equal(A.describe({...row,id:"bad"},"2 взрослых"),"");
assert.equal(A.describe({...row,hotel:"<x>"},"2 взрослых"),"");
assert.equal(A.describe({...row,nights:2},"2 взрослых"),"");
assert.equal(A.describe(row,""),"");
assert.ok(A.describe({...row,id:"an_"+"b".repeat(24)},"2 взрослых").includes("Номер варианта: an_"));
for(const file of ["preview.html","application-detail.html"]){const s=fs.readFileSync(file,"utf8");assert.ok(s.includes("agency-request.js")&&s.includes('id="agencyRequest"')&&s.includes("agencyRequest.clear()")&&s.includes("agencyRequest.refresh()"));}
console.log("JAMAICA_S06_AGENCY_REQUEST_PASS");
