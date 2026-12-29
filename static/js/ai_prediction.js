const aiLearning=document.getElementById("ai-learning");
const trainModelButton=document.getElementById("train-model-button");

function textNode(tag,className,text){
  const element=document.createElement(tag);
  if(className)element.className=className;
  element.textContent=text;
  return element;
}
function formattedNumber(value,digits=2){
  const number=Number(value);
  return Number.isFinite(number)?number.toFixed(digits):"—";
}
function renderHistoryChart(targetId,records,key,minimum,maximum,unit){
  const target=document.getElementById(targetId);
  target.replaceChildren();
  const values=records.filter(record=>record[key]!==null&&Number.isFinite(Number(record[key])));
  if(values.length<2){
    target.append(textNode("p","chart-empty",`Add at least two valid ${unit} records to view this trend.`));
    return;
  }
  const namespace="http://www.w3.org/2000/svg";
  const svg=document.createElementNS(namespace,"svg");
  svg.setAttribute("viewBox","0 0 600 240");
  svg.setAttribute("role","img");
  svg.setAttribute("aria-label",`Recorded ${unit} over time`);
  const left=42,right=18,top=18,bottom=38,width=600,height=240;
  const x=index=>left+(values.length===1?0:index*(width-left-right)/(values.length-1));
  const y=value=>top+(maximum-value)*(height-top-bottom)/(maximum-minimum);
  for(let step=0;step<=4;step++){
    const rating=minimum+(maximum-minimum)*step/4;
    const line=document.createElementNS(namespace,"line");
    line.setAttribute("x1",String(left));
    line.setAttribute("x2",String(width-right));
    line.setAttribute("y1",String(y(rating)));
    line.setAttribute("y2",String(y(rating)));
    line.setAttribute("class","chart-gridline");
    svg.append(line);
    const label=document.createElementNS(namespace,"text");
    label.setAttribute("x","25");
    label.setAttribute("y",String(y(rating)+4));
    label.setAttribute("class","chart-axis-label");
    label.textContent=Number.isInteger(rating)?String(rating):rating.toFixed(0);
    svg.append(label);
  }
  const points=values.map((record,index)=>`${x(index)},${y(Number(record[key]))}`).join(" ");
  const line=document.createElementNS(namespace,"polyline");
  line.setAttribute("points",points);
  line.setAttribute("class","chart-line");
  line.setAttribute("stroke","#A78BFA");
  svg.append(line);
  values.forEach((record,index)=>{
    const point=document.createElementNS(namespace,"circle");
    point.setAttribute("cx",String(x(index)));
    point.setAttribute("cy",String(y(Number(record[key]))));
    point.setAttribute("r","4");
    point.setAttribute("class","chart-point");
    const title=document.createElementNS(namespace,"title");
    title.textContent=`${record.date}: ${formattedNumber(record[key])}${unit==="mood"?" / 5":" h"}`;
    point.append(title);
    svg.append(point);
    const stride=Math.max(1,Math.ceil(values.length/5));
    if(index%stride===0||index===values.length-1){
      const label=document.createElementNS(namespace,"text");
      label.setAttribute("x",String(x(index)));
      label.setAttribute("y",String(height-10));
      label.setAttribute("text-anchor","middle");
      label.setAttribute("class","chart-axis-label");
      label.textContent=record.date.slice(5);
      svg.append(label);
    }
  });
  target.append(svg);
}
function renderStatistics(statistics){
  const target=document.getElementById("learning-statistics");
  target.replaceChildren();
  const labels={mood:"Mood",sleep:"Sleep",work:"Work / study",social:"Social interaction"};
  for(const [key,label] of Object.entries(labels)){
    const summary=statistics[key]||{};
    const row=document.createElement("div");
    row.className="learning-stat-row";
    row.append(textNode("span","",label));
    const suffix=key==="mood"?" / 5":" h";
    row.append(textNode("strong","",summary.mean===null?`—${suffix}`:`${formattedNumber(summary.mean)}${suffix}`));
    const count=Number(summary.count)||0;
    const range=count?`Range ${formattedNumber(summary.minimum)}–${formattedNumber(summary.maximum)}${key==="mood"?"": " h"}`:"No values recorded";
    row.append(textNode("small","",`${count} recorded values · ${range}`));
    target.append(row);
  }
}
function renderEvaluation(model){
  const target=document.getElementById("evaluation-summary");
  target.replaceChildren();
  const metrics=model?.evaluation_metrics;
  if(!metrics){
    target.textContent=model
      ?`Latest attempt: ${model.model_status.replaceAll("_"," ")}. No accepted evaluation metrics are available.`
      :"No model evaluation has been run. Training begins only after the 60-record learning period.";
    return;
  }
  const baseline=metrics.baseline;
  const candidate=metrics.metrics;
  const status=model.model_status.replaceAll("_"," ");
  target.append(textNode("p","",`Latest model status: ${status}. Model: ${model.model_name.replaceAll("_"," ")} ${model.model_version}.`));
  if(!candidate){
    if(metrics.reason)target.append(textNode("p","",metrics.reason));
    return;
  }
  const grid=document.createElement("div");
  grid.className="evaluation-metrics";
  const items=[
    ["Validation MAE",`${formattedNumber(candidate.mae)} mood points`],
    ["Validation RMSE",`${formattedNumber(candidate.rmse)} mood points`],
    ["Historical-average MAE",baseline?`${formattedNumber(baseline.mae)} mood points`:"Not available"],
    ["Baseline improvement",candidate.baseline_improvement===null?"Not demonstrated":`${formattedNumber(Number(candidate.baseline_improvement)*100,1)}%`],
    ["Validation examples",String(candidate.validation_examples??model.training_records??0)],
    ["Training records",String(model.training_records)]
  ];
  for(const [label,value] of items){
    const card=document.createElement("div");
    card.className="evaluation-metric";
    card.append(textNode("span","",label),textNode("strong","",value));
    grid.append(card);
  }
  target.append(grid);
  if(metrics.reason)target.append(textNode("p","",metrics.reason));
  if(candidate.r2===null)target.append(textNode("p","", "R² is not reported when validation data is too small."));
}
function renderPrediction(result){
  const card=document.getElementById("prediction-card");
  const value=document.getElementById("prediction-value");
  const status=document.getElementById("prediction-status");
  const details=document.getElementById("prediction-details");
  card.hidden=false;
  value.hidden=true;
  details.replaceChildren();
  if(!result.available){
    status.textContent=result.message;
    return;
  }
  status.textContent=`For ${result.target_date} · ${result.model_name.replaceAll("_"," ")} ${result.model_version}`;
  value.hidden=false;
  value.textContent=`${formattedNumber(result.predicted_mood)} / 5`;
  const addDetail=(label,detail)=>{
    const item=document.createElement("div");
    item.className="prediction-detail";
    item.append(textNode("strong","",label),textNode("span","",detail));
    details.append(item);
  };
  addDetail("Typical validation error",result.uncertainty?.mood_points===null
    ?"Not available":`About ${formattedNumber(result.uncertainty?.mood_points)} mood points (MAE; not a confidence interval).`);
  for(const [label,feature] of Object.entries(result.feature_explanations||{})){
    addDetail(label,formattedNumber(feature));
  }
  if(result.feature_explanation_note)details.append(textNode("p","prediction-limitations",result.feature_explanation_note));
}
function renderPredictionHistory(records){
  const body=document.getElementById("prediction-history");
  body.replaceChildren();
  document.getElementById("prediction-history-empty").hidden=records.length>0;
  for(const record of records){
    const row=document.createElement("tr");
    const cells=[
      record.target_date,
      `${formattedNumber(record.predicted_mood)} / 5`,
      (record.model_name||"").replaceAll("_"," "),
      record.model_version||"—"
    ];
    for(const value of cells)row.append(textNode("td","",value));
    body.append(row);
  }
}
async function loadAIPage(){
  try{
    const [learningResponse,modelResponse,evaluationResponse,historyResponse]=await Promise.all([
      fetch("/api/learning/status"),
      fetch("/api/model/status"),
      fetch("/api/model/evaluation"),
      fetch("/api/prediction/history")
    ]);
    const [learning,model,evaluation,history]=await Promise.all([
      learningResponse.json(),modelResponse.json(),evaluationResponse.json(),historyResponse.json()
    ]);
    for(const [response,result] of [[learningResponse,learning],[modelResponse,model],[evaluationResponse,evaluation],[historyResponse,history]]){
      if(!response.ok||!result.success)throw new Error(result.message||"Could not load personalized learning data.");
    }
    const data=learning.data;
    document.getElementById("learning-count").textContent=`${data.valid_records} / ${data.required_records}`;
    document.getElementById("learning-progress").style.width=`${data.progress_percent}%`;
    document.getElementById("learning-remaining").textContent=`${data.remaining_records} valid record${data.remaining_records===1?"":"s"} remaining · ${data.consecutive_examples} consecutive next-day examples`;
    document.getElementById("learning-message").textContent=data.message;
    const active=model.data.active;
    document.getElementById("model-status").textContent=active
      ?`Active model: ${active.model_name.replaceAll("_"," ")} ${active.model_version}`
      :data.eligible_for_evaluation?"Ready for chronological evaluation":"No personalized model is active";
    trainModelButton.disabled=!data.eligible_for_evaluation;
    trainModelButton.textContent=data.eligible_for_evaluation
      ?active?"Check for a better model":"Evaluate and train my model"
      :data.valid_records<data.required_records
        ?"Collect 60 valid records"
        :`Need ${data.minimum_consecutive_examples} consecutive examples`;
    renderHistoryChart("learning-mood-chart",data.history,"mood_rating",1,5,"mood");
    renderHistoryChart("learning-sleep-chart",data.history,"sleep_hours",0,24,"sleep");
    renderHistoryChart("learning-work-chart",data.history,"work_hours",0,24,"work/study");
    renderHistoryChart("learning-social-chart",data.history,"social_hours",0,24,"social interaction");
    renderStatistics(data.statistics);
    renderEvaluation(evaluation.data.model);
    renderPredictionHistory(history.data.records||[]);
    if(active){
      const response=await fetch("/api/prediction/next-day");
      const prediction=await response.json();
      if(!response.ok||!prediction.success)throw new Error(prediction.message||"Could not load the next-day estimate.");
      renderPrediction(prediction.data);
    }else{
      renderPrediction({
        available:false,
        message:"No model has passed evaluation. No personalized mood estimate is available."
      });
    }
    setMessage(dashboardMessage,"");
  }catch(error){
    setMessage(dashboardMessage,error.message||"Could not load personalized learning data.","error");
  }
}
trainModelButton.addEventListener("click",async()=>{
  trainModelButton.disabled=true;
  trainModelButton.textContent="Evaluating your history…";
  try{
    const response=await fetch("/api/model/train",{
      method:"POST",
      headers:{
        "Content-Type":"application/json",
        "X-CSRF-Token":aiLearning.dataset.csrf
      },
      body:"{}"
    });
    const result=await response.json();
    if(!response.ok||!result.success)throw new Error(result.message||"Model evaluation failed.");
    setMessage(dashboardMessage,result.message);
    await loadAIPage();
  }catch(error){
    setMessage(dashboardMessage,error.message||"Model evaluation failed.","error");
    trainModelButton.disabled=false;
    trainModelButton.textContent="Evaluate and train my model";
  }
});
loadAIPage();
