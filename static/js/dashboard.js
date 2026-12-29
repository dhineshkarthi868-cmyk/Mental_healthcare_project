const moodFaces={1:"😞",2:"🙁",3:"😐",4:"🙂",5:"😄"};
const moodNames={1:"Very low",2:"Low",3:"Okay",4:"Good",5:"Great"};
const todayKey=localDateKey(new Date());

function localDateKey(value){
  return `${value.getFullYear()}-${String(value.getMonth()+1).padStart(2,"0")}-${String(value.getDate()).padStart(2,"0")}`;
}
function dateLabel(value,options={month:"short",day:"numeric"}){
  return new Intl.DateTimeFormat(undefined,options).format(new Date(`${value}T12:00:00`));
}
function numericValue(value){
  const parsed=Number(value);
  return Number.isFinite(parsed)?parsed:null;
}
function formatHours(value){
  const number=numericValue(value);
  return number===null?"—":`${number.toFixed(number%1?1:0)} h`;
}
function setMessage(element,text,type=""){
  element.textContent=text;
  element.className=type?`dashboard-message ${type}`:"dashboard-message";
}
function sortedWithValue(records,key){
  return records.filter(record=>numericValue(record[key])!==null);
}
function mean(records,key){
  const values=sortedWithValue(records,key).map(record=>numericValue(record[key]));
  return values.length?values.reduce((sum,value)=>sum+value,0)/values.length:null;
}
function weekStart(dateString){
  const value=new Date(`${dateString}T12:00:00Z`);
  value.setUTCDate(value.getUTCDate()-((value.getUTCDay()+6)%7));
  return value.toISOString().slice(0,10);
}
function groupedAverage(records,key,groupKey,labelForKey){
  const groups=new Map();
  for(const record of records){
    if(numericValue(record[key])===null)continue;
    const keyValue=groupKey(record.date);
    if(!groups.has(keyValue))groups.set(keyValue,[]);
    groups.get(keyValue).push(record);
  }
  return [...groups.entries()].sort(([left],[right])=>left.localeCompare(right)).map(([group,items])=>({
    label:labelForKey(group),
    date:group,
    value:mean(items,key)
  }));
}
function weeklyAverages(records,key){
  return groupedAverage(records,key,weekStart,group=>dateLabel(group,{month:"short",day:"numeric"}));
}
function monthlyAverages(records,key){
  return groupedAverage(records,key,value=>value.slice(0,7),group=>{
    const [year,month]=group.split("-").map(Number);
    return new Intl.DateTimeFormat(undefined,{month:"short"}).format(new Date(year,month-1,1));
  });
}
function svgEmpty(target,message="No records yet. Complete a daily check-in to see your chart."){
  target.innerHTML=`<div class="chart-empty">${message}</div>`;
}
function renderLineChart(target,records,key,{minimum=0,maximum=null,color="#22D3EE",unit="",mood=false}={}){
  const values=sortedWithValue(records,key);
  if(!values.length){svgEmpty(target);return}
  const width=600,height=250,left=48,right=20,top=18,bottom=42;
  const chartWidth=width-left-right,chartHeight=height-top-bottom;
  const low=mood?1:minimum;
  const high=maximum??Math.max(low+1,dataMax);
  const x=index=>left+(values.length===1?chartWidth/2:index*chartWidth/(values.length-1));
  const y=value=>top+chartHeight-(value-low)/(high-low)*chartHeight;
  const grid=Array.from({length:5},(_,index)=>{
    const value=low+(high-low)*index/4;
    const position=y(value);
    return `<line class="chart-gridline" x1="${left}" y1="${position}" x2="${width-right}" y2="${position}"/><text class="chart-axis-label" x="${left-9}" y="${position+4}" text-anchor="end">${value.toFixed(mood?0:1)}</text>`;
  }).join("");
  const points=values.map((record,index)=>`${x(index)},${y(numericValue(record[key]))}`).join(" ");
  const markers=values.map((record,index)=>`<circle class="chart-point" cx="${x(index)}" cy="${y(numericValue(record[key]))}" r="4"><title>${dateLabel(record.date,{year:"numeric",month:"short",day:"numeric"})}: ${numericValue(record[key])}${unit}</title></circle>`).join("");
  const labelStride=Math.max(1,Math.ceil(values.length/6));
  const labels=values.map((record,index)=>index%labelStride===0||index===values.length-1?`<text class="chart-axis-label" x="${x(index)}" y="${height-12}" text-anchor="middle">${record.label||dateLabel(record.date)}</text>`:"").join("");
  target.innerHTML=`<svg class="data-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${key.replaceAll("_"," ")} chart">
    ${grid}<polyline class="chart-line" points="${points}" stroke="${color}"/>${markers}${labels}
    <text class="chart-unit" x="${left}" y="12">${unit}</text>
  </svg>`;
}
function renderBarChart(target,records,{color="#8B5CF6",unit="h",maximum=null}={}){
  if(!records.length){svgEmpty(target);return}
  const width=600,height=250,left=45,right=18,top=18,bottom=46;
  const chartWidth=width-left-right,chartHeight=height-top-bottom;
  const values=records.map(record=>numericValue(record.value));
  const max=maximum??Math.max(1,...values);
  const step=chartWidth/records.length,barWidth=Math.min(34,step*.58);
  const grid=Array.from({length:5},(_,index)=>{
    const value=max*index/4;
    const position=top+chartHeight*(1-index/4);
    return `<line class="chart-gridline" x1="${left}" y1="${position}" x2="${width-right}" y2="${position}"/><text class="chart-axis-label" x="${left-8}" y="${position+4}" text-anchor="end">${value.toFixed(0)}</text>`;
  }).join("");
  const bars=records.map((record,index)=>{
    const value=values[index];
    const barHeight=value/max*chartHeight;
    const barX=left+index*step+(step-barWidth)/2;
    const labelStride=Math.max(1,Math.ceil(records.length/7));
    const label=index%labelStride===0||index===records.length-1;
    return `<rect class="chart-bar" x="${barX}" y="${top+chartHeight-barHeight}" width="${barWidth}" height="${barHeight}" rx="5" fill="${color}"><title>${record.label}: ${value}${unit}</title></rect>${label?`<text class="chart-axis-label" x="${barX+barWidth/2}" y="${height-12}" text-anchor="middle">${record.label}</text>`:""}`;
  }).join("");
  target.innerHTML=`<svg class="data-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Recorded ${unit} bar chart">${grid}${bars}</svg>`;
}
function renderDistribution(target,records){
  const counts=[1,2,3,4,5].map(rating=>({rating,count:records.filter(record=>Number(record.mood_rating)===rating).length}));
  const maximum=Math.max(1,...counts.map(item=>item.count));
  const width=600,height=250,left=78,right=28,top=18,rowHeight=42;
  const bars=counts.map((item,index)=>{
    const y=top+index*rowHeight;
    const barWidth=(width-left-right)*item.count/maximum;
    return `<text class="distribution-face" x="13" y="${y+22}">${moodFaces[item.rating]}</text><text class="chart-axis-label" x="43" y="${y+21}">${item.rating}/5</text><rect class="distribution-track" x="${left}" y="${y+3}" width="${width-left-right}" height="22" rx="8"/><rect class="distribution-bar" x="${left}" y="${y+3}" width="${barWidth}" height="22" rx="8"/><text class="chart-axis-label" x="${Math.min(width-right-3,left+barWidth+8)}" y="${y+20}">${item.count}</text>`;
  }).join("");
  if(!records.some(record=>record.mood_rating!==null)){svgEmpty(target);return}
  target.innerHTML=`<svg class="data-chart distribution-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Mood rating distribution">${bars}</svg>`;
}
function renderComparison(target,records){
  const values=records.filter(record=>numericValue(record.sleep_hours)!==null&&numericValue(record.mood_rating)!==null);
  if(!values.length){svgEmpty(target,"Record both sleep and mood on a day to compare them.");return}
  const width=600,height=250,left=52,right=22,top=20,bottom=40;
  const plotWidth=width-left-right,plotHeight=height-top-bottom;
  const x=value=>left+numericValue(value)/24*plotWidth;
  const y=value=>top+plotHeight-(numericValue(value)-1)/4*plotHeight;
  const grid=Array.from({length:5},(_,index)=>{
    const mood=1+index;
    const sleep=index*6;
    return `<line class="chart-gridline" x1="${left}" y1="${y(mood)}" x2="${width-right}" y2="${y(mood)}"/><text class="chart-axis-label" x="${left-9}" y="${y(mood)+4}" text-anchor="end">${mood}</text><text class="chart-axis-label" x="${x(sleep)}" y="${height-12}" text-anchor="middle">${sleep}</text>`;
  }).join("");
  const points=values.map(record=>`<circle class="chart-point" cx="${x(record.sleep_hours)}" cy="${y(record.mood_rating)}" r="5"><title>${dateLabel(record.date,{year:"numeric",month:"short",day:"numeric"})}: ${record.sleep_hours} h sleep, mood ${record.mood_rating}/5</title></circle>`).join("");
  target.innerHTML=`<svg class="data-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Sleep hours compared with mood rating">${grid}${points}<text class="chart-unit" x="${left}" y="12">Mood rating</text><text class="chart-unit" x="${width-right}" y="${height-2}" text-anchor="end">Sleep hours</text></svg>`;
}
function renderActivityComparison(target,records,keyFn,labelFn){
  const work=groupedAverage(records,"work_hours",keyFn,labelFn);
  const social=groupedAverage(records,"social_hours",keyFn,labelFn);
  if(!work.length&&!social.length){svgEmpty(target);return}
  const labels=[...new Set([...work,...social].map(item=>item.date))].sort();
  const workMap=new Map(work.map(item=>[item.date,item.value]));
  const socialMap=new Map(social.map(item=>[item.date,item.value]));
  const maximum=Math.max(1,...work.map(item=>item.value),...social.map(item=>item.value));
  const width=600,height=250,left=45,right=18,top=28,bottom=44;
  const chartWidth=width-left-right,chartHeight=height-top-bottom,step=chartWidth/labels.length;
  const barWidth=Math.min(15,step*.28);
  const bars=labels.map((label,index)=>{
    const center=left+step*(index+.5);
    const workValue=workMap.get(label),socialValue=socialMap.get(label);
    const makeBar=(value,x,color,title)=>value===undefined?"":`<rect class="chart-bar" x="${x}" y="${top+chartHeight-value/maximum*chartHeight}" width="${barWidth}" height="${value/maximum*chartHeight}" rx="4" fill="${color}"><title>${title}: ${value.toFixed(1)} h</title></rect>`;
    const labelStride=Math.max(1,Math.ceil(labels.length/7));
    return `${makeBar(workValue,center-barWidth-2,"#8B5CF6","Work / study")} ${makeBar(socialValue,center+2,"#22D3EE","Social")}${index%labelStride===0||index===labels.length-1?`<text class="chart-axis-label" x="${center}" y="${height-12}" text-anchor="middle">${labelFn(label)}</text>`:""}`;
  }).join("");
  const grid=Array.from({length:5},(_,index)=>{
    const val=maximum*index/4,position=top+chartHeight*(1-index/4);
    return `<line class="chart-gridline" x1="${left}" y1="${position}" x2="${width-right}" y2="${position}"/><text class="chart-axis-label" x="${left-8}" y="${position+4}" text-anchor="end">${val.toFixed(0)}</text>`;
  }).join("");
  target.innerHTML=`<svg class="data-chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Work and social hours comparison">${grid}${bars}<g class="chart-legend"><rect x="${left}" y="5" width="10" height="10" rx="2" fill="#8B5CF6"/><text x="${left+15}" y="14">Work / study</text><rect x="${left+118}" y="5" width="10" height="10" rx="2" fill="#22D3EE"/><text x="${left+133}" y="14">Social</text></g></svg>`;
}
function averageInRange(records,key,from,to){
  return mean(records.filter(record=>record.date>=from&&record.date<=to),key);
}
function renderSummary(data){
  const records=data.records;
  const today=data.today;
  const previous=data.previous_mood;
  document.getElementById("current-date").textContent=new Intl.DateTimeFormat(undefined,{weekday:"long",year:"numeric",month:"long",day:"numeric"}).format(new Date());
  document.getElementById("checkin-status").textContent=today?"Today's check-in is complete":"Today's check-in is still open";
  document.getElementById("mood-emoji").textContent=today?.mood_rating?moodFaces[today.mood_rating]:"—";
  document.getElementById("mood-rating").textContent=today?.mood_rating?`${today.mood_rating}/5 · ${moodNames[today.mood_rating]}`:"No rating today";
  document.getElementById("previous-mood").textContent=previous?`Previous: ${moodFaces[previous.mood_rating]} ${previous.mood_rating}/5 · ${dateLabel(previous.date)}`:"Previous: no earlier mood";
  const latestSleep=[...records].reverse().find(record=>record.sleep_hours!==null);
  document.getElementById("sleep-latest").textContent=latestSleep?formatHours(latestSleep.sleep_hours):"—";
  const average=mean(records,"sleep_hours");
  document.getElementById("sleep-average").textContent=`Average: ${average===null?"—":formatHours(average)}`;
  const lastWeekStart=localDateKey(new Date(Date.now()-6*86400000));
  const priorWeekStart=localDateKey(new Date(Date.now()-13*86400000));
  const priorWeekEnd=localDateKey(new Date(Date.now()-7*86400000));
  const thisWeek=averageInRange(records,"sleep_hours",lastWeekStart,todayKey);
  const priorWeek=averageInRange(records,"sleep_hours",priorWeekStart,priorWeekEnd);
  let trend="Not enough data";
  if(thisWeek!==null&&priorWeek!==null){
    const difference=thisWeek-priorWeek;
    trend=Math.abs(difference)<.15?"Steady":`${difference>0?"↑":"↓"} ${Math.abs(difference).toFixed(1)} h vs prior week`;
  }
  document.getElementById("sleep-trend").textContent=`Trend: ${trend}`;
  document.getElementById("work-today").textContent=formatHours(today?.work_hours);
  document.getElementById("social-today").textContent=formatHours(today?.social_hours);
  const activityText=today?`Recorded today: ${formatHours(today.work_hours)} work / study and ${formatHours(today.social_hours)} social.`:"No activity recorded yet.";
  document.getElementById("activity-summary-note").textContent=today?"Daily record saved":"No activity recorded yet.";
  document.getElementById("activity-daily-summary").textContent=activityText;
  const learning=data.learning;
  const progress=Number(learning.progress_percent)||0;
  const validRecords=Number(learning.valid_records)||0;
  const requiredRecords=Number(learning.required_records)||60;
  document.getElementById("learning-progress-label").textContent=`${validRecords} / ${requiredRecords} records`;
  document.getElementById("learning-progress-bar").style.width=`${Math.max(0,Math.min(100,progress))}%`;
  document.getElementById("learning-progress-note").textContent=learning.message;
}
function renderHistory(records){
  const body=document.getElementById("recent-checkins");
  body.replaceChildren();
  document.getElementById("history-empty").hidden=records.length>0;
  for(const record of records){
    const row=document.createElement("tr");
    const mood=record.mood_rating?`${moodFaces[record.mood_rating]} ${record.mood_rating}/5`:"—";
    const values=[dateLabel(record.date,{year:"numeric",month:"short",day:"numeric"}),mood,formatHours(record.sleep_hours),formatHours(record.work_hours),formatHours(record.social_hours)];
    for(const value of values){
      const cell=document.createElement("td");
      cell.textContent=value;
      row.append(cell);
    }
    const action=document.createElement("td");
    if(record.date===todayKey){
      const edit=document.createElement("a");
      edit.href="/dashboard/daily-checkin";
      edit.className="table-action";
      edit.textContent="Edit today";
      action.append(edit);
    }else{
      action.textContent="—";
    }
    row.append(action);
    body.append(row);
  }
}
function renderCharts(records){
  const dailyMood=records.slice(-30).map(record=>({...record,label:dateLabel(record.date)}));
  renderLineChart(document.getElementById("mood-daily-chart"),dailyMood,"mood_rating",{minimum:1,maximum:5,mood:true,unit:" / 5",color:"#A78BFA"});
  renderLineChart(document.getElementById("mood-weekly-chart"),weeklyAverages(records,"mood_rating"),"value",{minimum:1,maximum:5,mood:true,unit:" / 5",color:"#A78BFA"});
  renderLineChart(document.getElementById("mood-monthly-chart"),monthlyAverages(records,"mood_rating"),"value",{minimum:1,maximum:5,mood:true,unit:" / 5",color:"#A78BFA"});
  renderDistribution(document.getElementById("mood-distribution-chart"),records);
  const sleepRecords=sortedWithValue(records,"sleep_hours").slice(-14).map(record=>({...record,label:dateLabel(record.date)}));
  renderBarChart(document.getElementById("sleep-weekly-chart"),sleepRecords.map(record=>({label:record.label,value:numericValue(record.sleep_hours)})),{color:"#22D3EE",maximum:24});
  renderBarChart(document.getElementById("sleep-monthly-chart"),monthlyAverages(records,"sleep_hours").slice(-12),{color:"#22D3EE",maximum:24});
  renderComparison(document.getElementById("sleep-mood-chart"),records);
  const workRecords=sortedWithValue(records,"work_hours").slice(-14).map(record=>({...record,label:dateLabel(record.date)}));
  const socialRecords=sortedWithValue(records,"social_hours").slice(-14).map(record=>({...record,label:dateLabel(record.date)}));
  renderBarChart(document.getElementById("work-daily-chart"),workRecords.map(record=>({label:record.label,value:numericValue(record.work_hours)})),{color:"#A78BFA",maximum:24});
  renderBarChart(document.getElementById("social-daily-chart"),socialRecords.map(record=>({label:record.label,value:numericValue(record.social_hours)})),{color:"#22D3EE",maximum:24});
  renderActivityComparison(document.getElementById("activity-weekly-chart"),records,weekStart,group=>dateLabel(group,{month:"short",day:"numeric"}));
  renderActivityComparison(document.getElementById("activity-monthly-chart"),records,value=>value.slice(0,7),group=>{
    const [year,month]=group.split("-").map(Number);
    return new Intl.DateTimeFormat(undefined,{month:"short"}).format(new Date(year,month-1,1));
  });
}
async function loadDashboard(){
  try{
    const [overviewResponse,learningResponse]=await Promise.all([
      fetch("/api/dashboard/overview"),
      fetch("/api/learning/status")
    ]);
    const overview=await overviewResponse.json();
    const learning=await learningResponse.json();
    if(!overviewResponse.ok||!overview.success)throw new Error(overview.message||"Could not load dashboard data.");
    if(!learningResponse.ok||!learning.success)throw new Error(learning.message||"Could not load learning status.");
    const data=overview.data;
    data.learning=learning.data;
    renderSummary(data);
    renderHistory(data.recent_checkins);
    renderCharts(data.records);
    setMessage(dashboardMessage,"");
  }catch(error){
    setMessage(dashboardMessage,error.message||"Could not load dashboard data.","error");
  }
}
document.getElementById("current-date").textContent=new Intl.DateTimeFormat(undefined,{weekday:"long",year:"numeric",month:"long",day:"numeric"}).format(new Date());
loadDashboard();
