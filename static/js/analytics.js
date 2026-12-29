const analyticsError=document.getElementById("analytics-error");
const analyticsEmpty=document.getElementById("analytics-empty");
const analyticsContent=document.getElementById("analytics-content");

function dateKey(date){
  return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,"0")}-${String(date.getDate()).padStart(2,"0")}`;
}
function average(records,key){
  const values=records.map(record=>record[key]).filter(value=>value!==null&&value!==undefined).map(Number).filter(Number.isFinite);
  return values.length?values.reduce((sum,value)=>sum+value,0)/values.length:null;
}
function setValue(id,value){
  document.getElementById(id).textContent=value;
}
function renderPeriod(records,prefix,label){
  const mood=average(records,"mood_rating");
  const sleep=average(records,"sleep_hours");
  const activityRecords=records.filter(record=>record.work_hours!==null||record.social_hours!==null);
  const activityValues=activityRecords.map(record=>(Number(record.work_hours)||0)+(Number(record.social_hours)||0));
  const activity=activityValues.length?(activityValues.reduce((sum,value)=>sum+value,0)/activityValues.length).toFixed(1):null;
  setValue(`${prefix}-mood`,mood===null?"—":`${mood.toFixed(1)} / 5`);
  setValue(`${prefix}-sleep`,sleep===null?"—":`${sleep.toFixed(1)} h`);
  setValue(`${prefix}-activity`,activity===null?"—":`${activity} h`);
  setValue(`${prefix}-mood-note`,`${records.filter(record=>record.mood_rating!==null).length} mood records · ${label}`);
  setValue(`${prefix}-sleep-note`,`${records.filter(record=>record.sleep_hours!==null).length} sleep records · ${label}`);
  setValue(`${prefix}-activity-note`,`${activityRecords.length} activity records · average per recorded day · ${label}`);
}
async function loadAnalytics(){
  try{
    const response=await fetch("/api/dashboard/overview");
    const result=await response.json();
    if(!response.ok||!result.success)throw new Error(result.message||"Could not load analytics.");
    const records=result.data.records;
    if(!records.length){
      analyticsContent.hidden=true;
      analyticsEmpty.hidden=false;
      return;
    }
    const now=new Date();
    const today=dateKey(now);
    const weekStart=dateKey(new Date(now.getFullYear(),now.getMonth(),now.getDate()-6));
    const monthStart=dateKey(new Date(now.getFullYear(),now.getMonth(),now.getDate()-29));
    const weekRecords=records.filter(record=>record.date>=weekStart&&record.date<=today);
    const monthRecords=records.filter(record=>record.date>=monthStart&&record.date<=today);
    renderPeriod(weekRecords,"week","last 7 days");
    renderPeriod(monthRecords,"month","last 30 days");
    for(let rating=1;rating<=5;rating++){
      setValue(`rating-${rating}`,records.filter(record=>Number(record.mood_rating)===rating).length);
    }
    analyticsContent.hidden=false;
    analyticsEmpty.hidden=true;
  }catch(error){
    analyticsError.textContent=error.message||"Could not load analytics.";
    analyticsError.className="auth-message error";
  }
}
loadAnalytics();
