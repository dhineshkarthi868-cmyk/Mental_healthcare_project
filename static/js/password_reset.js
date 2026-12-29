const forgot=document.getElementById("forgot-form"),reset=document.getElementById("reset-form");
async function submitForm(form,url,payload){
  const button=form.querySelector("button[type=submit]");
  button.classList.add("loading");
  button.disabled=true;
  const message=document.getElementById("auth-message");
  try{
    const response=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":form.dataset.csrf},body:JSON.stringify(payload)});
    const result=await response.json();
    message.textContent=result.message;
    message.className=`auth-message ${result.success?"success":"error"}`;
  }catch(error){
    message.textContent="Unable to connect. Please try again.";
    message.className="auth-message error";
  }finally{
    button.classList.remove("loading");
    button.disabled=false;
  }
}
if(forgot){forgot.addEventListener("submit",event=>{event.preventDefault();const data=Object.fromEntries(new FormData(forgot));data.csrf_token=forgot.dataset.csrf;submitForm(forgot,"/api/auth/forgot-password",data)})}
if(reset){reset.addEventListener("submit",async event=>{event.preventDefault();const data=Object.fromEntries(new FormData(reset));data.token=reset.dataset.token;data.csrf_token=reset.dataset.csrf;await submitForm(reset,"/api/auth/reset-password",data);if(document.getElementById("auth-message").classList.contains("success"))setTimeout(()=>location.href="/api/auth/login",900)})}
