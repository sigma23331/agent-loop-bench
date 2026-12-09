**Issue Text**

Email sending broken in debug mode with callback

Description

When sending emails with `MailSender` in debug mode with a callback function, the callback is not being executed properly. The issue occurs because the callback function is not being called with the expected parameters.

I have a simple spider that sends email notifications, and I'm using the debug mode during development. When I provide a callback function to the `send` method, it's not receiving the message data as expected.

Here's a minimal example to reproduce the issue:

```python
from io import BytesIO
from scrapy.mail import MailSender

def callback_function(to=None, subject=None, body=None, cc=None, attach=None, msg=None):
    print(f"Email sent to {to} with subject: {subject}")

# Create a test attachment
attach = BytesIO()
attach.write(b'content')
attach.seek(0)
attachs = [('attachment', 'text/plain', attach)]

# Send email with debug=True
mailsender = MailSender(debug=True)
mailsender.send(
    to=['test@example.org'], 
    subject='Test Subject', 
    body='Test Body', 
    attachs=attachs, 
    _callback=callback_function
)
```

Expected behavior:
- The callback function should be called with the email details

Actual behavior:
- The callback function is not called at all in debug mode

This issue affects all email sending with attachments, HTML content, and UTF-8 encoded content when in debug mode with a callback.

Work in `/testbed`. Submit the source changes through the working tree. The offline verifier uses the official repository tests. Python source changes in the implementation package are graded.
