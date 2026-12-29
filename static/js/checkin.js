const checkinForm=document.getElementById("checkin-form");
const checkinMessage=document.getElementById("checkin-message");
const statusLabel=document.getElementById("today-checkin-status");
const saveLabel=document.getElementById("save-checkin-label");
let existingCheckin=false;

function showCheckinMessage(text,type="error"){
  checkinMessage.textContent=text;
  checkinMessage.className=`auth-message ${type}`;
}
function fillForm(record){
  checkinForm.reset();
  for(const field of ["sleep_hours","work_hours","social_hours"]){
    checkinForm.elements[field].value=record?.[field]??"";
  }
  if(record?.mood_rating){
    const moodInput=checkinForm.querySelector(`input[name="mood_rating"][value="${record.mood_rating}"]`);
    if(moodInput)moodInput.checked=true;
  }
  existingCheckin=Boolean(record);
  statusLabel.textContent=record?"Today's check-in is loaded. You can update it below.":"No check-in saved for today yet.";
  saveLabel.textContent=record?"Update today's check-in":"Save today's check-in";
}
async function loadToday(){
  try{
    const response=await fetch("/api/checkin/today");
    const result=await response.json();
    if(!response.ok||!result.success)throw new Error(result.message||"Could not load today's check-in.");
    fillForm(result.data);
  }catch(error){
    statusLabel.textContent=error.message||"Could not load today's check-in.";
  }
}
checkinForm.addEventListener("submit",async event=>{
  event.preventDefault();
  const payload=Object.fromEntries(new FormData(checkinForm));
  payload.mood_rating=payload.mood_rating||null;
  for(const field of ["sleep_hours","work_hours","social_hours"])payload[field]=payload[field]||null;
  if(Object.values(payload).every(value=>value===null)){
    showCheckinMessage("Enter at least one check-in value.");
    return;
  }
  const button=checkinForm.querySelector('button[type="submit"]');
  button.disabled=true;
  button.classList.add("loading");
  try{
    const response=await fetch(existingCheckin?"/api/checkin/today":"/api/checkin",{
      method:existingCheckin?"PUT":"POST",
      headers:{"Content-Type":"application/json","X-CSRF-Token":checkinForm.dataset.csrf},
      body:JSON.stringify(payload)
    });
    const result=await response.json();
    if(!response.ok||!result.success)throw new Error(result.message||"Could not save the check-in.");
    showCheckinMessage(result.message,"success");
    fillForm(result.data);
  }catch(error){
    showCheckinMessage(error.message||"Could not save the check-in.");
  }finally{
    button.disabled=false;
    button.classList.remove("loading");
  }
});
loadToday();
