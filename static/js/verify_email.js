const form=document.getElementById("verify-form"),boxes=[...document.querySelectorAll(".otp-box")],message=document.getElementById("auth-message"),resend=document.getElementById("resend-button"),emailInput=document.getElementById("verification-email");
function showMessage(text,type="error"){message.textContent=text;message.className=`auth-message ${type}`}
let cooldownTimer;
function startResendCooldown(seconds){
  if(cooldownTimer)window.clearInterval(cooldownTimer);
  let remaining=seconds;
  resend.disabled=true;
  resend.textContent=`Resend code in ${remaining}s`;
  cooldownTimer=window.setInterval(()=>{
    remaining-=1;
    if(remaining<=0){
      window.clearInterval(cooldownTimer);
      resend.disabled=false;
      resend.textContent="Resend verification code";
      return;
    }
    resend.textContent=`Resend code in ${remaining}s`;
  },1000);
}
boxes.forEach((box,index)=>{box.addEventListener("input",()=>{box.value=box.value.replace(/\D/g,"").slice(0,1);if(box.value&&boxes[index+1])boxes[index+1].focus()});box.addEventListener("keydown",event=>{if(event.key==="Backspace"&&!box.value&&boxes[index-1])boxes[index-1].focus()});});
document.querySelector(".otp-inputs").addEventListener("paste",event=>{event.preventDefault();const digits=(event.clipboardData.getData("text").match(/\d/g)||[]).slice(0,6).join("");[...digits].forEach((digit,index)=>boxes[index].value=digit);boxes[Math.min(digits.length,5)].focus()});
form.addEventListener("submit",async event=>{event.preventDefault();const otp=boxes.map(box=>box.value).join("");if(otp.length!==6)return showMessage("Enter all six digits.");const email=emailInput.value.trim();if(!email)return showMessage("Enter your email address.");const button=form.querySelector("button[type=submit]");button.classList.add("loading");button.disabled=true;try{const response=await fetch("/api/auth/verify-email",{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":form.dataset.csrf},body:JSON.stringify({email,otp,csrf_token:form.dataset.csrf})});const result=await response.json();showMessage(result.message,result.success?"success":"error");if(result.success)setTimeout(()=>location.href="/api/auth/login",700)}catch(error){showMessage("Unable to connect. Please try again.")}finally{button.classList.remove("loading");button.disabled=false}});
startResendCooldown(60);
resend.addEventListener("click",async()=>{const email=emailInput.value.trim();if(!email){showMessage("Enter your email address.");return}resend.disabled=true;try{const response=await fetch("/api/auth/resend-otp",{method:"POST",headers:{"Content-Type":"application/json","X-CSRF-Token":form.dataset.csrf},body:JSON.stringify({email,csrf_token:form.dataset.csrf})});const result=await response.json();showMessage(result.message,result.success?"success":"error");if(response.ok){startResendCooldown(60)}else if(result.retry_after){startResendCooldown(result.retry_after)}else{resend.disabled=false}}catch(error){showMessage("Unable to resend the code.");resend.disabled=false}});
