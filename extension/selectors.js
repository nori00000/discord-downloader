// Discord DOM 변경 시 이 파일을 갱신합니다.
var SELECTORS = Object.freeze({
  scroller: '[data-list-id="chat-messages"], [class*="scrollerInner"]',
  message: '[id^="chat-messages-"]',
  author: '[class*="username"], [data-author-name]',
  body: '[id^="message-content-"], [class*="messageContent"]',
  time: 'time[datetime]',
  reply: '[class*="repliedMessage"]',
  edited: '[class*="edited"], [aria-label*="수정됨"], [aria-label*="edited"]',
  attachment: 'a[href*="cdn.discordapp.com/attachments/"], a[href*="media.discordapp.net/attachments/"]',
  image: 'img[src*="cdn.discordapp.com/attachments/"], img[src*="media.discordapp.net/attachments/"]'
});
