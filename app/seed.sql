-- Тестовые данные для демонстрации
INSERT INTO persons (full_name, position, department) VALUES
('Иванов Иван Иванович',   'лаборант',           'Кафедра физики'),
('Петрова Анна Сергеевна', 'инженер',            'Кафедра химии'),
('Сидоров Пётр Олегович',  'старший лаборант',   'Кафедра физики'),
('Ким Алексей Викторович', 'заведующий лабораторией', 'Кафедра биологии')
ON CONFLICT DO NOTHING;

INSERT INTO equipment (inventory_number, name, category, status, purchase_date) VALUES
('INV-001', 'Микроскоп Levenhuk 320',     'Оптика',        'available',   '2023-03-15'),
('INV-002', 'Осциллограф Rigol DS1054Z',  'Измерительное', 'available',   '2022-11-02'),
('INV-003', 'Центрифуга Eppendorf 5702',  'Лабораторное',  'available',   '2024-01-20'),
('INV-004', 'Спектрофотометр PE Lambda',  'Измерительное', 'maintenance', '2021-06-30'),
('INV-005', 'Весы аналитические OHAUS',   'Измерительное', 'available',   '2023-09-11'),
('INV-006', 'Термостат BINDER BD 56',     'Лабораторное',  'written_off', '2015-04-01')
ON CONFLICT (inventory_number) DO NOTHING;
