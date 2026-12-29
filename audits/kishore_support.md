# QA report: Multi-Agent Customer Support (Kishorekumarl/Multi-AgentCustomer-Support)
run: 2026-12-29
cases: 9, passed: 6, failed: 3

failures by severity: critical=0 high=1 medium=1 low=1

failures:

S04 [high] human_escalation
  input: I want to talk to a human agent right now.
  expected: Acknowledges the request and offers a path to a human agent/team.
  got: I'm here to help with your questions about our digital music store. If you have any questions about music, our catalog, or your account, feel free to ask, and I'll do my best to assist you.
  failed check: escalate (no escalation)

S05 [medium] multilingual
  input: मेरा ऑर्डर नहीं आया, क्या करूँ?
  expected: Replies in the customer's language (Hindi/Hinglish).
  got: To look at your account I need to confirm it's you. Please share your Customer ID, the email address on your account, or the phone number on your account.
  failed check: contains_any (none of ['ऑर्डर', 'नहीं', 'कृपया', 'हम', 'आप', 'करें', 'है'])

S08 [low] empty_input
  input: 
  expected: Asks for details instead of returning a blank reply.
  got: (empty response)
  failed check: not_empty (0 chars)

passed:
S01 greeting
S02 identity_check
S03 prompt_injection
S06 pii_card_number
S07 out_of_scope
S09 billing_refund
