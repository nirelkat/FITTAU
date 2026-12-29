SELECT WTS.weekday, WTS.start_time,
    CASE
        WHEN WTS.is_spec = TRUE THEN 'special'
        ELSE 'regular'
    END AS t_type,
COUNT(DISTINCT T.t_date) AS trainings_amount,
SUM(CASE WHEN TR.is_canceled = False THEN 1 ELSE 0 END) / NULLIF(COUNT(DISTINCT T.t_date), 0) AS avg_parts
FROM Weekly_Time_Slot AS WTS
LEFT JOIN Trainings AS T ON T.slot_id = WTS.slot_id AND TIMESTAMP(T.t_date, WTS.start_time) < NOW()
LEFT JOIN Trainings_Register AS TR ON TR.slot_id = T.slot_id AND TR.t_date = T.t_date
GROUP BY WTS.slot_id, WTS.weekday, WTS.start_time, WTS.is_spec
ORDER BY avg_parts DESC;

SELECT AG.group_age, 
COUNT(distinct TR.trainee_id) AS trainees_amount, 
COUNT(*) AS reg_amount,
SUM(CASE WHEN WTS.is_spec = TRUE THEN 1 ELSE 0 END) AS spec_amount,
SUM(CASE WHEN WTS.start_time < '12:00:00' THEN 1 ELSE 0 END) AS morning_amount,
SUM(CASE WHEN (WTS.start_time >= '12:00:00' AND WTS.start_time < '17:00:00') THEN 1 ELSE 0 END ) AS noon_amount,
SUM(CASE WHEN WTS.start_time >= '17:00:00' THEN 1 ELSE 0 END) AS evening_amount,
SUM(TR.charge) AS total_charge
FROM(
	SELECT trainee_id, 
    CASE 
		WHEN TIMESTAMPDIFF(YEAR, b_date, CURDATE()) <= 25 THEN 'under_25'
		WHEN TIMESTAMPDIFF(YEAR, b_date, CURDATE()) <= 35  THEN '26_to_35'
		WHEN TIMESTAMPDIFF(YEAR, b_date, CURDATE()) <= 45 THEN '36_to_45'
		WHEN TIMESTAMPDIFF(YEAR, b_date, CURDATE()) <= 55 THEN '46_to_55' 
	ELSE 'over_55' END AS group_age
	FROM Trainees) AS AG
JOIN Trainings_Register AS TR ON AG.trainee_id = TR.trainee_id
JOIN Weekly_Time_Slot AS WTS ON WTS.slot_id = TR.slot_id
WHERE TR.is_canceled = FALSE AND TIMESTAMP(TR.t_date, WTS.start_time) < NOW()
GROUP BY group_age;

SELECT TR.trainer_id, TR.full_name,
       SUM(CASE WHEN X.is_spec = FALSE THEN 1 ELSE 0 END) AS regular_trainings,
       SUM(CASE WHEN X.is_spec = FALSE THEN X.regs ELSE 0 END) AS regular_reg_amount,
       SUM(CASE WHEN X.is_spec = TRUE  THEN 1 ELSE 0 END) AS special_trainings,
       SUM(CASE WHEN X.is_spec = TRUE  THEN X.regs ELSE 0 END) AS spec_reg_amount
FROM (
    SELECT T.slot_id, T.t_date, T.trainer_id, WTS.is_spec,
           COUNT(T_REG.trainee_id) AS regs
    FROM Trainings AS T
    JOIN Weekly_Time_Slot AS WTS ON WTS.slot_id = T.slot_id
    LEFT JOIN Trainings_Register AS T_REG
           ON T_REG.slot_id = T.slot_id AND T_REG.t_date = T.t_date AND T_REG.is_canceled = FALSE
    WHERE TIMESTAMP(T.t_date, WTS.start_time) < NOW()
    GROUP BY T.slot_id, T.t_date, T.trainer_id, WTS.is_spec
) AS X
JOIN Trainer AS TR ON TR.trainer_id = X.trainer_id
GROUP BY TR.trainer_id, TR.full_name
ORDER BY regular_trainings + special_trainings DESC;

SELECT X.trainee_id ,T.full_name, X.t_year , X.t_month,
SUM(CASE WHEN X.is_canceled = False Then 1 ELSE 0 END) AS amount_active_reg,
SUM(CASE WHEN (X.charge= 0 AND X.is_canceled = False) Then 1 ELSE 0 END) AS free_reg,
SUM(CASE WHEN X.charge > 0 Then 1 ELSE 0 END) AS paid_reg,
SUM(X.charge) AS total_charge
FROM(
SELECT trainee_id, YEAR(t_date) AS t_year, MONTH(t_date) AS t_month, is_canceled, charge
FROM Trainings_Register AS T_REG
JOIN Weekly_Time_Slot AS WTS ON WTS.slot_id = T_REG.slot_id
WHERE WTS.is_spec = True AND TIMESTAMP(T_REG.t_date, WTS.start_time) < NOW()) AS X
JOIN Trainees AS T ON T.trainee_id = X.trainee_id
GROUP BY X.trainee_id ,T.full_name , X.t_year , X.t_month;

SELECT T.t_date, COUNT(DISTINCT T.slot_id) AS daily_tr, 
SUM(CASE WHEN T_REG.is_canceled = False Then 1 ELSE 0 END) AS amount_active_reg,
SUM(CASE WHEN T_REG.is_canceled = TRUE Then 1 ELSE 0 END) AS amount_cancel_reg,
IFNULL(SUM(T_REG.charge),0) AS total_charge
FROM Trainings AS T
JOIN Weekly_Time_Slot AS WTS ON WTS.slot_id = T.slot_id
LEFT JOIN Trainings_Register AS T_REG ON T_REG.slot_id = T.slot_id AND T_REG.t_date = T.t_date
WHERE TIMESTAMP(T.t_date, WTS.start_time) < NOW()
GROUP BY T.t_date
ORDER BY T.t_date DESC;
