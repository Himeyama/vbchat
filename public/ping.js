// 生存確認の間隔を刻む。裏に回ったタブはタイマーが間引かれるので、Worker で刻む
setInterval(() => postMessage(0), 3000);
