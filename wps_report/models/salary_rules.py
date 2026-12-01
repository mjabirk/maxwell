#Basic Salary
contract = localdict.get('contract') or version
paid_work_types = [
    "WORK100", "002.00", "PAIDLEAVE106", "LEAVE110", "Business",
    "Sick_Leave", "Leave_Reimbursement", "Termination", "Resignation"
]
Paid_Days = 0
for work_type in paid_work_types:
    work_entries = worked_days.get(work_type)
    if work_entries:
        for wd in work_entries:
            Paid_Days += wd.number_of_days

# --- 2. Get Total Days in the Month (Computed Once) ---
month = payslip.date_from.month
year = payslip.date_from.year
if month == 2:
    if (year % 4 == 0 and year % 100 != 0) or (year % 400 == 0):
        tot_days = 29
    else:
        tot_days = 28
elif month in [1, 3, 5, 7, 8, 10, 12]:
    tot_days = 31
else:
    tot_days = 30

# If no worked days entries exist on payslip, default to full month
if not worked_days and tot_days > 0:
    Paid_Days = tot_days

# --- 3. Calculate Prorated Salary (Computed Once) ---
actual_salary = 0
proration_factor = 1.0

if tot_days > 0:
    # Calculate the proration factor
    proration_factor = Paid_Days / tot_days
    actual_salary += round(contract.wage * proration_factor)
    actual_salary += round(contract.accommodation_allowance * proration_factor)
    actual_salary += round(contract.food_allowance * proration_factor)
    actual_salary += round(contract.transportation_allowance * proration_factor)
    actual_salary += round(contract.other_allowance * proration_factor)

# Store in localdict for subsequent rules
localdict['tot_days'] = tot_days
localdict['Paid_Days'] = Paid_Days
localdict['proration_factor'] = proration_factor
localdict['actual_salary'] = actual_salary
localdict['contract'] = contract
tot_days = localdict.get('tot_days', 30)
proration_factor = localdict.get('proration_factor', 1.0)
# Clear worked_days pre-seed in categories['BASIC'] so Basic Salary is not double-counted
categories['BASIC'] = 0
result = round((tot_days) and contract.wage * proration_factor or 0)




#End of Service 
date_from = contract.date_start
date_to = payslip.date_from

leave_model = employee.leave_ids if 'leave_ids' in employee._fields else (employee.x_leave_ids if 'x_leave_ids' in employee._fields else payslip.env['hr.leave'])
leave_type_field = 'work_entry_type_id' if 'work_entry_type_id' in payslip.env['hr.leave']._fields else 'holiday_status_id'

leaves = leave_model.search([
    ('employee_id', '=', employee.id),
    ('state', '=', 'validate'),
    ('request_date_from', '<=', payslip.date_to),
    ('request_date_from', '>=', payslip.date_from),
    (f'{leave_type_field}.name', 'in', ['Termination', 'Resignation']),
])
if leaves:
    date_to = leaves[0].request_date_from
delay = (date_to - date_from).days + 1

unpaid_leaves = leave_model.search([
    ('employee_id', '=', employee.id),
    ('state', '=', 'validate'),
    ('request_date_from', '>=', date_from),
    ('request_date_to', '<=', payslip.date_to),
    (f'{leave_type_field}.name', 'in', ['Unpaid', 'Absent', 'Eligible_Leave']),
])
unpaid_days = 0
for unpaid_leave in unpaid_leaves:
    unpaid_days += unpaid_leave.number_of_days
if delay <= unpaid_days:
    delay = 0
else:
    delay = delay - unpaid_days
result = round((contract.eos_days * delay / 365) * (contract.wage) / (365 / 12)) or 0




#End of Service Accrual
date_from = contract.date_start
date_to = payslip.date_from

leave_model = employee.leave_ids if 'leave_ids' in employee._fields else (employee.x_leave_ids if 'x_leave_ids' in employee._fields else payslip.env['hr.leave'])
leave_type_field = 'work_entry_type_id' if 'work_entry_type_id' in payslip.env['hr.leave']._fields else 'holiday_status_id'

leaves = leave_model.search([
    ('employee_id', '=', employee.id),
    ('state', '=', 'validate'),
    ('request_date_from', '<=', payslip.date_to),
    ('request_date_from', '>=', payslip.date_from),
    (f'{leave_type_field}.name', 'in', ['Termination', 'Resignation']),
])
if leaves:
    date_to = leaves[0].request_date_from
delay = (date_to - date_from).days + 1

unpaid_leaves = leave_model.search([
    ('employee_id', '=', employee.id),
    ('state', '=', 'validate'),
    ('request_date_from', '>=', date_from),
    ('request_date_to', '<=', payslip.date_to),
    (f'{leave_type_field}.name', 'in', ['Unpaid', 'Absent', 'Eligible_Leave']),
])
unpaid_days = 0
for unpaid_leave in unpaid_leaves:
    unpaid_days += unpaid_leave.number_of_days
if delay <= unpaid_days:
    delay = 0
else:
    delay = delay - unpaid_days
result = round((contract.eos_days * delay / 365) * (contract.wage) / (365 / 12)) or 0