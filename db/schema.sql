# Technician Profile Management
CREATE TABLE IF NOT EXISTS department (
    departmentid INT AUTO_INCREMENT PRIMARY KEY,
    deptname VARCHAR(60) NOT NULL UNIQUE,
    location VARCHAR(60)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS technician (
    email VARCHAR(80) PRIMARY KEY,
    firstname VARCHAR(40) NOT NULL,
    lastname VARCHAR(40) NOT NULL,
    passwordhash VARCHAR(255) NOT NULL,
    jobtitle VARCHAR(60),
    techrole VARCHAR(20) NOT NULL,
    accountstatus VARCHAR(15) NOT NULL DEFAULT 'Active',
    createdat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    departmentid INT,
    mustchangepassword BOOLEAN NOT NULL DEFAULT FALSE,
    updatedat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    sessionversion INT NOT NULL DEFAULT 0,
    FOREIGN KEY (departmentid) REFERENCES department (departmentid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS specialty (
    specialtyid INT AUTO_INCREMENT PRIMARY KEY,
    specialtyname VARCHAR(50) NOT NULL UNIQUE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS techspecialty (
    techspecialtyid INT AUTO_INCREMENT PRIMARY KEY,
    email VARCHAR(80) NOT NULL,
    specialtyid INT NOT NULL,
    UNIQUE (email, specialtyid),
    FOREIGN KEY (email) REFERENCES technician (email),
    FOREIGN KEY (specialtyid) REFERENCES specialty (specialtyid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

# Support Group Management
CREATE TABLE IF NOT EXISTS supportgroup (
    groupid INT AUTO_INCREMENT PRIMARY KEY,
    groupname VARCHAR(60) NOT NULL UNIQUE,
    groupdesc VARCHAR(300),
    grouptype VARCHAR(15) NOT NULL,
    grouptypevalue VARCHAR(60) NOT NULL,
    privacylevel VARCHAR(15) NOT NULL,
    groupstatus VARCHAR(15) NOT NULL DEFAULT 'Active',
    owneremail VARCHAR(80) NOT NULL,
    createdat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (owneremail) REFERENCES technician (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS groupmember (
    groupmemberid INT AUTO_INCREMENT PRIMARY KEY,
    groupid INT NOT NULL,
    email VARCHAR(80) NOT NULL,
    memberrole VARCHAR(15) NOT NULL,
    joinedat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    memberstatus VARCHAR(15) NOT NULL DEFAULT 'Active',
    UNIQUE (groupid, email),
    FOREIGN KEY (groupid) REFERENCES supportgroup (groupid),
    FOREIGN KEY (email) REFERENCES technician (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

# Messaging and Shift Handoffs
CREATE TABLE IF NOT EXISTS technicianshift (
    technicianshiftid INT AUTO_INCREMENT PRIMARY KEY,
    email VARCHAR(80) NOT NULL,
    shiftname VARCHAR(20) NOT NULL,
    startsat DATETIME NOT NULL,
    endsat DATETIME NOT NULL,
    UNIQUE (email, startsat),
    FOREIGN KEY (email) REFERENCES technician (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS ticket (
    ticketid INT AUTO_INCREMENT PRIMARY KEY,
    tickettitle VARCHAR(120) NOT NULL,
    ticketcategory VARCHAR(40) NOT NULL,
    ticketstatus VARCHAR(15) NOT NULL,
    assignedemail VARCHAR(80),
    groupid INT,
    createdat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (assignedemail) REFERENCES technician (email),
    FOREIGN KEY (groupid) REFERENCES supportgroup (groupid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS message (
    messageid INT AUTO_INCREMENT PRIMARY KEY,
    senderemail VARCHAR(80) NOT NULL,
    groupid INT,
    receiveremail VARCHAR(80),
    ticketid INT,
    messagebody TEXT NOT NULL,
    confidentiality VARCHAR(15) NOT NULL,
    messagestatus VARCHAR(15) NOT NULL,
    sentat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    lasteditedat DATETIME,
    FOREIGN KEY (senderemail) REFERENCES technician (email),
    FOREIGN KEY (groupid) REFERENCES supportgroup (groupid),
    FOREIGN KEY (receiveremail) REFERENCES technician (email),
    FOREIGN KEY (ticketid) REFERENCES ticket (ticketid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS handoff (
    handoffid INT AUTO_INCREMENT PRIMARY KEY,
    fromemail VARCHAR(80) NOT NULL,
    toemail VARCHAR(80) NOT NULL,
    handoffnotes VARCHAR(500),
    handoffstatus VARCHAR(15) NOT NULL DEFAULT 'Pending',
    createdat DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    acknowledgedat DATETIME,
    dueat DATETIME,
    FOREIGN KEY (fromemail) REFERENCES technician (email),
    FOREIGN KEY (toemail) REFERENCES technician (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE IF NOT EXISTS handoffitem (
    handoffitemid INT AUTO_INCREMENT PRIMARY KEY,
    handoffid INT NOT NULL,
    ticketid INT NOT NULL,
    itemnotes VARCHAR(300),
    UNIQUE (handoffid, ticketid),
    FOREIGN KEY (handoffid) REFERENCES handoff (handoffid),
    FOREIGN KEY (ticketid) REFERENCES ticket (ticketid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
